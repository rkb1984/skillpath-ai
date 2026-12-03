
"""
SkillPath AI - Persistent document vector storage.

Uses deterministic local TF-IDF embeddings.
No external embedding API is required.
"""

import json
import re

from pathlib import Path

import chromadb
import sklearn

from chromadb.config import Settings
from sklearn.feature_extraction.text import (
    TfidfVectorizer,
)

from src.ingestion.utils import (
    write_json,
    canonical_json_bytes,
    sha256_bytes,
)


COLLECTION_NAME = "employee_evidence"

EMBEDDING_VERSION = "tfidf-1.0.0"

VECTORIZER_CONFIG = {
    "lowercase": True,
    "ngram_range": (1, 2),
    "norm": "l2",
    "sublinear_tf": True,
    "dtype": "float64",
}


def new_vectorizer():

    config = dict(VECTORIZER_CONFIG)

    # Scikit-learn expects a numeric dtype.
    config["dtype"] = float

    return TfidfVectorizer(
        **config
    )


def open_client(path):

    return chromadb.PersistentClient(
        path=str(path),
        settings=Settings(
            anonymized_telemetry=False
        ),
    )


def corpus_fingerprint(documents):

    descriptor = [
        {
            "source_id": row["source_id"],
            "text": row["text"],
        }
        for row in documents
    ]

    return sha256_bytes(
        canonical_json_bytes(descriptor)
    )


def build_vector_store(
    bundle,
    release_dir,
):

    directory = (
        Path(release_dir) / "vector"
    )

    directory.mkdir(
        parents=True,
        exist_ok=True,
    )

    documents = []

    for item in bundle["documents"]:

        metadata = item["metadata"]

        document = {

            **metadata,

            "text": item["text"],

            "lineage": metadata["_lineage"],

        }

        documents.append(document)

    documents.sort(
        key=lambda row: row["source_id"]
    )

    report = bundle["report"]

    # Keep the corpus so query transformation
    # can reproduce the same TF-IDF model.
    #
    # No pickle or untrusted model deserialization
    # is needed for this small prototype.

    corpus = [
        {
            "source_id": row["source_id"],
            "text": row["text"],
        }
        for row in documents
    ]

    write_json(
        directory / "corpus.json",
        corpus,
    )

    model_metadata = {
        "embedding_version":
            EMBEDDING_VERSION,

        "sklearn_version":
            sklearn.__version__,

        "vectorizer_config":
            VECTORIZER_CONFIG,

        "corpus_sha256":
            corpus_fingerprint(documents),

        "quality_run_id":
            report["quality_run_id"],

        "decision_cutoff":
            report["decision_cutoff"],
    }

    if not documents:

        raise ValueError(
            "No eligible documents to index"
        )

    vectorizer = new_vectorizer()

    matrix = vectorizer.fit_transform([
        row["text"]
        for row in documents
    ])

    # Short documents in our synthetic dataset
    # are indexed as one retrieval unit each.

    embeddings = matrix.toarray().tolist()

    model_metadata["dimensions"] = (
        matrix.shape[1]
    )

    model_metadata["vocabulary_sha256"] = (
        sha256_bytes(
            canonical_json_bytes({
                term: int(index)
                for term, index in (
                    vectorizer.vocabulary_.items()
                )
            })
        )
    )

    write_json(
        directory / "embedding_manifest.json",
        model_metadata,
    )

    client = open_client(
        directory / "chroma"
    )

    # Explicitly disable the default embedder.
    # Chroma's default collection distance is L2.

    collection = client.create_collection(
        name=COLLECTION_NAME,
        embedding_function=None,
    )

    metadatas = []

    for row in documents:

        metadatas.append({
            "source_id":
                row["source_id"],
            
            "employee_id":
                row["employee_id"],

            "source_type":
                row["source_type"],

            "title":
                row["title"],

            "effective_at":
                row["effective_at"],

            "available_at":
                row["available_at"],

            "file_path":
                row["file_path"],

            "bronze_snapshot_id":
                report["bronze_snapshot_id"],

            "quality_run_id":
                report["quality_run_id"],

            "source_record_number":
                row["lineage"][
                    "source_record_number"
                ],
        })

    collection.add(
        ids=[
            row["source_id"]
            for row in documents
        ],
        embeddings=embeddings,
        documents=[
            row["text"]
            for row in documents
        ],
        metadatas=metadatas,
    )

    count = collection.count()

    if count != len(documents):

        raise ValueError(
            "Vector store reconciliation failed"
        )

    indexed = collection.get(
        include=["metadatas"]
    )

    if set(indexed["ids"]) != {
        row["source_id"]
        for row in documents
    }:

        raise ValueError(
            "Vector document inventory mismatch"
        )

    return {
        "collection": COLLECTION_NAME,
        "document_count": count,
        "embedding_dimensions": matrix.shape[1],
        "embedding_version": EMBEDDING_VERSION,
        "corpus_sha256":
            model_metadata["corpus_sha256"],
        "distance_metric": "squared_l2",
        "path": "vector/chroma",
    }


class DocumentRetriever:

    def __init__(self, release_dir):

        self.release_dir = Path(
            release_dir
        )

        release_manifest = json.loads(
            (
                self.release_dir
                / "manifest.json"
            ).read_text(encoding="utf-8")
        )

        if release_manifest.get(
            "status"
        ) != "SUCCESS":

            raise ValueError(
                "Storage release is incomplete"
            )

        directory = (
            self.release_dir / "vector"
        )

        metadata = json.loads(
            (
                directory
                / "embedding_manifest.json"
            ).read_text(encoding="utf-8")
        )

        if metadata["embedding_version"] != (
            EMBEDDING_VERSION
        ):

            raise ValueError(
                "Unsupported embedding version"
            )

        if metadata["sklearn_version"] != (
            sklearn.__version__
        ):

            raise ValueError(
                "Embedding library version mismatch"
            )

        expected_config = json.loads(
            json.dumps(VECTORIZER_CONFIG)
        )

        if metadata["vectorizer_config"] != (
            expected_config
        ):

            raise ValueError(
                "Embedding configuration mismatch"
            )

        if metadata["quality_run_id"] != (
            release_manifest["quality_run_id"]
        ):

            raise ValueError(
                "Embedding release identity mismatch"
            )

        corpus = json.loads(
            (
                directory / "corpus.json"
            ).read_text(encoding="utf-8")
        )

        if corpus_fingerprint(corpus) != (
            metadata["corpus_sha256"]
        ):

            raise ValueError(
                "Embedding corpus integrity failed"
            )

        self.vectorizer = new_vectorizer()

        matrix = self.vectorizer.fit_transform([
            row["text"]
            for row in corpus
        ])

        if matrix.shape[1] != (
            metadata["dimensions"]
        ):

            raise ValueError(
                "Embedding dimension mismatch"
            )

        vocabulary_hash = sha256_bytes(
            canonical_json_bytes({
                term: int(index)
                for term, index in (
                    self.vectorizer.vocabulary_.items()
                )
            })
        )

        if vocabulary_hash != (
            metadata["vocabulary_sha256"]
        ):

            raise ValueError(
                "Embedding vocabulary mismatch"
            )

        self.client = open_client(
            directory / "chroma"
        )

        self.collection = (
            self.client.get_collection(
                name=COLLECTION_NAME,
                embedding_function=None,
            )
        )

        if self.collection.count() != len(corpus):

            raise ValueError(
                "Vector collection count mismatch"
            )

    def search(
        self,
        employee_id,
        query,
        top_k=3,
    ):

        if not re.fullmatch(
            r"EMP\d+",
            employee_id,
        ):

            raise ValueError(
                "Valid employee scope is required"
            )

        if not isinstance(query, str) or not query.strip():

            raise ValueError(
                "Search query cannot be empty"
            )

        if (
            type(top_k) is not int
            or not 1 <= top_k <= 20
        ):

            raise ValueError(
                "top_k must be between 1 and 20"
            )

        query_vector = (
            self.vectorizer.transform([query])
        )

        # A completely out-of-vocabulary query
        # provides no lexical evidence of relevance.

        if query_vector.nnz == 0:

            return []

        scope = {
            "employee_id": employee_id
        }

        eligible = self.collection.get(
            where=scope,
            include=["metadatas"],
        )

        available_count = len(
            eligible["ids"]
        )

        if available_count == 0:

            return []

        results = self.collection.query(
            query_embeddings=(
                query_vector.toarray().tolist()
            ),
            n_results=min(
                top_k,
                available_count,
            ),
            where=scope,
            include=[
                "documents",
                "metadatas",
                "distances",
            ],
        )

        output = []

        for source_id, text, metadata, distance in zip(
            results["ids"][0],
            results["documents"][0],
            results["metadatas"][0],
            results["distances"][0],
        ):

            if metadata["employee_id"] != employee_id:

                raise RuntimeError(
                    "Employee scope violation"
                )

            # Both vectors use L2 normalization.
            similarity = max(
                0.0,
                min(
                    1.0,
                    1.0 - float(distance) / 2.0,
                ),
            )

            # Ignore documents with effectively
            # no vocabulary overlap.
            if similarity <= 1e-6:

                continue

            output.append({
                "source_id": source_id,
                "employee_id":
                    metadata["employee_id"],
                "source_type":
                    metadata["source_type"],
                "title":
                    metadata["title"],
                "text": text,
                "similarity":
                    round(similarity, 6),
                "metadata": metadata,
            })

        return output
