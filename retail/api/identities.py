"""Provision workshop accounts offline and read their salted hashes by username."""
import json
import os
from azure.cosmos import CosmosClient, PartitionKey
from azure.cosmos.exceptions import CosmosResourceNotFoundError, CosmosResourceExistsError

def container(create=False):
    db = CosmosClient(os.environ["COSMOS_ENDPOINT"], os.environ["COSMOS_KEY"],
                      enable_endpoint_discovery=False).get_database_client(os.environ["COSMOS_DATABASE"])
    name = os.environ.get("COSMOS_USERS_CONTAINER","users")
    users = (db.create_container_if_not_exists(id=name,partition_key=PartitionKey(path="/username"))
             if create else db.get_container_client(name))
    if users.read()["partitionKey"]["paths"] != ["/username"]:
        raise ValueError("The workshop identity container requires /username")
    return users

class CosmosUsers:
    def __init__(self):
        self.container = container()
    def get(self, username):
        if not isinstance(username,str) or not username.isascii() or not username.isalnum():
            return None
        try:
            return self.container.read_item(item="retail-"+username,partition_key=username)
        except CosmosResourceNotFoundError:
            return None

if __name__=="__main__":
    import argparse
    from dotenv import dotenv_values
    p=argparse.ArgumentParser()
    p.add_argument("--server-env",required=True)
    args=p.parse_args()
    users=container(create=True)
    for name,account in json.loads(dotenv_values(args.server_env)["USERS_JSON"]).items():
        doc={"id":"retail-"+name,"username":name,"role":account["role"],"hash":account["hash"]}
        try:
            users.create_item(doc)
        except CosmosResourceExistsError:
            prior=users.read_item(doc["id"],partition_key=name)
            if any(prior.get(k)!=v for k,v in doc.items()):
                raise ValueError("An existing workshop identity has different credentials")
    print("Workshop hashed identities provisioned")
