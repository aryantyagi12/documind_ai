
import duckdb

connection = duckdb.connect("data/documents.duckdb")

print("\nDOCUMENTS TABLE")

print(
    connection.execute(
        "SELECT * FROM documents"
    ).fetchdf()
)

print("\nEXTRACTION RUNS TABLE")

print(
    connection.execute(
        "SELECT * FROM extraction_runs"
    ).fetchdf()
)

print("\nEXTRACTED FIELDS TABLE")

print(
    connection.execute(
        "SELECT * FROM extracted_fields"
    ).fetchdf()
)

connection.close()
