
from pathlib import Path

dataset_folder = Path("dataset/CUAD_v1")

target = "LIMEENERGYCO_09_09_1999"

matches = [
    path for path in dataset_folder.rglob("*.pdf")
    if target.lower() in path.name.lower()
]

print("Matching PDF files:", len(matches))

for path in matches:
    print(path)
