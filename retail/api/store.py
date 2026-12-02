"""Identical versioned point-read contract for SQLite and Cosmos NoSQL."""
import hashlib
import json
import os
import sqlite3
from contextlib import closing
from pathlib import Path

def document_id(version, date, family):
    # Families such as BREAD/BAKERY cannot appear verbatim in Cosmos IDs.
    return f"{version}-{date}-{hashlib.sha256(family.encode()).hexdigest()[:24]}"

def cosmos_container(create=False):
    from azure.cosmos import CosmosClient, PartitionKey
    client = CosmosClient(os.environ["COSMOS_ENDPOINT"], credential=os.environ["COSMOS_KEY"],
                          enable_endpoint_discovery=False)
    db_name = os.environ.get("COSMOS_DATABASE","store-sale-workshop")
    name = os.environ.get("COSMOS_CONTAINER","forecasts")
    if create:
        db = client.create_database_if_not_exists(db_name)
        return db.create_container_if_not_exists(id=name, partition_key=PartitionKey(path="/store_nbr"))
    return client.get_database_client(db_name).get_container_client(name)

class LocalStore:
    def __init__(self, path):
        self.uri = Path(path).resolve().as_uri() + "?mode=ro"
    def read(self, item, store):
        with closing(sqlite3.connect(self.uri, uri=True)) as conn:
            row = conn.execute("SELECT body FROM documents WHERE store=? AND id=?", (store,item)).fetchone()
        return json.loads(row[0]) if row else None

class CosmosStore:
    def __init__(self, container):
        self.container = container
        self.field = partition_field(container)
    def read(self, item, store):
        from azure.cosmos.exceptions import CosmosResourceNotFoundError
        try:
            return self.container.read_item(item=item, partition_key=partition_value(self.field, store))
        except CosmosResourceNotFoundError:
            return None

def partition_field(container):
    paths = container.read()["partitionKey"]["paths"]
    if paths not in (["/store_nbr"], ["/product_id"]):
        raise ValueError(f"Unsupported projection partition key {paths}")
    return paths[0][1:]

def partition_value(field, store):
    return store if field == "store_nbr" else f"store-sale:store:{store}"

def open_store(artifacts):
    backend = os.environ.get("PROJECTION_BACKEND","sqlite")
    if backend == "sqlite":
        return LocalStore(artifacts / "projection.sqlite")
    if backend == "cosmos":
        return CosmosStore(cosmos_container())
    raise ValueError("PROJECTION_BACKEND must be sqlite or cosmos")
