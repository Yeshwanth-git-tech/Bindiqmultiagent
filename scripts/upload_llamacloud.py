"""
Upload the policy corpus to LlamaIndex Cloud and create/populate the managed index.

Run once (or whenever the corpus changes):
    python scripts/upload_llamacloud.py

Requires in .env:
    LLAMA_CLOUD_API_KEY=llx-...
    LLAMA_CLOUD_INDEX=bindiq-policies          # any name you like
    LLAMA_CLOUD_PROJECT=Default                # your project name in the console

After this runs, the main pipeline's RAG agent will use the cloud index
automatically (get_retriever() prefers LlamaCloud when these vars are set).
"""
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

try:
    from dotenv import load_dotenv
    load_dotenv()
except ImportError:
    pass

POLICY_DIR = Path(__file__).resolve().parent.parent / "data" / "policies"


def main():
    key = os.environ.get("LLAMA_CLOUD_API_KEY")
    index_name = os.environ.get("LLAMA_CLOUD_INDEX")
    project = os.environ.get("LLAMA_CLOUD_PROJECT", "Default")
    if not key or not index_name:
        sys.exit("Set LLAMA_CLOUD_API_KEY and LLAMA_CLOUD_INDEX in .env first.")

    from llama_cloud_services import LlamaCloudIndex
    from llama_index.core import SimpleDirectoryReader

    docs = SimpleDirectoryReader(str(POLICY_DIR)).load_data()
    print(f"Loaded {len(docs)} policy documents from {POLICY_DIR}")

    index = LlamaCloudIndex.from_documents(
        docs,
        name=index_name,
        project_name=project,
        api_key=key,
    )
    print(f"Created/updated LlamaCloud index '{index_name}' in project '{project}'.")
    print("The RAG agent will now use it automatically.")


if __name__ == "__main__":
    main()
