from industflow_starter.db import close_clients, get_client


def test_mongo_clients_are_reused_per_uri():
    uri = "mongodb://localhost:27017/mip_demo"
    close_clients()
    assert get_client(uri) is get_client(uri)
    close_clients()
