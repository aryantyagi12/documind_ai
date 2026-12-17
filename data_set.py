
from huggingface_hub import snapshot_download

path = snapshot_download(
    repo_id="theatticusproject/cuad",
    repo_type="dataset",
    local_dir="./dataset",
    max_workers=4
)

print("Dataset downloaded successfully!")
print("Location:", path)
