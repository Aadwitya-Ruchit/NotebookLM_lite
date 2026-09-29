from fastapi import FastAPI

app = FastAPI(title="RAG Notebook API")


@app.get("/health")
def health():
    return {"status": "ok"}