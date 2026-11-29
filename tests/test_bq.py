from google.auth.credentials import AnonymousCredentials

from piyolog import bq


def test_build_client_labels_all_query_and_load_jobs() -> None:
    client = bq.build_client("test-project", credentials=AnonymousCredentials())

    assert client.default_query_job_config.labels == bq.JOB_LABELS
    assert client.default_load_job_config.labels == bq.JOB_LABELS
