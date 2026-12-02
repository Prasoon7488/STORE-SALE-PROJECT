"""Publish an immutable snapshot of a completed local batch to Blob or Azurite."""
import argparse
import os
from pathlib import Path
from azure.core.exceptions import ResourceExistsError
from azure.storage.blob import BlobServiceClient
from retail.contract import digest, read_json

def publish(lake, container_name):
    client = BlobServiceClient.from_connection_string(os.environ["AZURE_STORAGE_CONNECTION_STRING"],
                                                       api_version="2023-11-03")
    container = client.get_container_client(container_name)
    try:
        container.create_container()
    except ResourceExistsError:
        pass
    pointer = read_json(lake / "current.json")
    batch = pointer["batch_id"]
    folders = [lake / "bronze" / batch, lake / "silver" / batch, lake / pointer["gold"]]
    files = sorted(p for folder in folders for p in folder.rglob("*") if p.is_file())
    for p in files:
        name = p.relative_to(lake).as_posix()
        sha = digest(p)
        blob = container.get_blob_client(name)
        try:
            with p.open("rb") as stream:
                blob.upload_blob(stream,overwrite=False,metadata={"sha256":sha})
        except ResourceExistsError:
            pass
        props = blob.get_blob_properties()
        if props.size != p.stat().st_size or props.metadata.get("sha256") != sha:
            raise ValueError(f"Conflicting immutable blob {name}")
    print(f"Verified {len(files)} blob sizes and SHA-256 metadata in {container_name} for {batch}")
    client.close()

if __name__ == "__main__":
    p=argparse.ArgumentParser()
    p.add_argument("--lake",type=Path,default=Path("lake"))
    p.add_argument("--container",default="store-sale-lake")
    a=p.parse_args()
    publish(a.lake,a.container)
