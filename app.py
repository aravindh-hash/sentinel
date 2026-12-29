from src.core.jira_client import fetch_ticket, fetch_comments
from utils.file_loader import load_uploaded_documents
from src.core.ollama_client import call_llm
from src.core.prompt_builder import build_prompt
from utils.exporter import export_md, export_docx


def main():

    print("\n=== QA COPILOT ===")
    print("1. Test Plan")
    print("2. Test Cases")
    print("3. Both")

    choice = input("Select: ").strip()

    if choice == "1":
        mode = "test_plan"
    elif choice == "2":
        mode = "test_cases"
    else:
        mode = "both"

    ticket_id = input("Jira Ticket ID: ")

    print("\n📥 Fetching Jira ticket...")
    ticket = fetch_ticket(ticket_id)
    comments = fetch_comments(ticket_id)

    print("\n📁 Open file picker to select documents...")
    docs = load_uploaded_documents()
    print(f"📄 Documents loaded successfully")

    print("\n🧠 Generating prompt...")
    prompt = build_prompt(ticket, comments, docs, mode)

    print("\n🤖 Running LLM...")
    result = call_llm(prompt)

    export_md(ticket_id, result, mode)
    export_docx(ticket_id, result, mode)

    print("\n✅ DONE")
    print("Output saved in /generated")


if __name__ == "__main__":
    main()