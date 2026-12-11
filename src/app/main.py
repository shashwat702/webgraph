import os
from pathlib import Path

import uvicorn
from dotenv import load_dotenv

# load_dotenv must be before DEFAULT_MODEL_NAME
load_dotenv(override=True)

from fastapi import FastAPI, BackgroundTasks, HTTPException
from fastapi.responses import JSONResponse
from fastapi.middleware.cors import CORSMiddleware
from datetime import datetime, timezone
import uuid

from app import utils
from app.local_data_api import router as local_data_router
# Legacy model dependencies are loaded only by the legacy routes. This lets the
# opt-in fixture module run without downloading transformers or requiring HF keys.
from evidence_graph.api import router as evidence_router
from policy_graph.api import router as policy_router
from drift_audit.api import router as drift_router

DEFAULT_MODEL_NAME = os.getenv("HF_MODEL_ID", "Qwen/Qwen2.5-7B-Instruct")

app = FastAPI(
    title="LLM-WebToGraph",
    description="""This project uses LangChain and Hugging Face-hosted Qwen models to transform data from different sources (web 
    links/csv) to knowledge graph and store then in neo4j DB.""",
    version="0.1.0",
)
app.include_router(evidence_router)
app.include_router(policy_router)
app.include_router(drift_router)
app.include_router(local_data_router)

# Add CORS middleware
app.add_middleware(
    CORSMiddleware,
    allow_origins=[
        "http://localhost:5173",
        "http://127.0.0.1:5173",
        "http://localhost:3000",
    ],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

@app.exception_handler(Exception)
async def general_exception_handler(request, exc):
    return JSONResponse(
        status_code=500,
        content={
            "status": "error",
            "message": str(exc),
            "data": None
        }
    )

@app.get("/query_graph/{question}")
def query_graph(question: str):
    """
    The query_graph function takes a question as input and returns the answer to that question.
    """
    try:
        from services.cypher_qa import CypherQa
        graph_cypher_qachain = CypherQa(model_name=DEFAULT_MODEL_NAME)
        if not graph_cypher_qachain.neo4j_instance.graph:
             return JSONResponse(
                 status_code=200,
                 content={
                     "status": "error",
                     "data": None,
                     "message": "Neo4j connection is not available. Please check your configuration."
                 }
             )
        response = graph_cypher_qachain.run(question)
        return JSONResponse(
            status_code=200,
            content={
                "status": "success",
                "data": {
                    "answer": response,
                    "query_type": "graph_query"
                },
                "message": None
            }
        )
    except Exception as e:
        return JSONResponse(
            status_code=500,
            content={
                "status": "error",
                "message": f"Error initializing Graph QA: {str(e)}",
                "data": None
            }
        )


@app.get("/generate_tags_from_html")
async def generate_tags_html(background_tasks: BackgroundTasks):
    current_dir = os.path.dirname(os.path.abspath(__file__)) # src/app
    src_dir = os.path.dirname(current_dir) # src
    root_dir = os.path.dirname(src_dir) # project root
    
    datasources_path = os.path.join(src_dir, 'datalayer', 'datasources.yml')
    if not os.path.exists(datasources_path):
         datasources_path = os.path.join(root_dir, 'src', 'datalayer', 'datasources.yml')
    
    try:
        from services.Identity_retrival_for_html import NameIdentityRetrievalForHtml
        ner = NameIdentityRetrievalForHtml(model_name=DEFAULT_MODEL_NAME, data_path=datasources_path)
        if not ner.neo4j_instance.graph:
             return JSONResponse(
                 status_code=503,
                 content={
                     "status": "error",
                     "message": "Neo4j connection not available.",
                     "data": None
                 }
             )
        
        task_id = str(uuid.uuid4())
        background_tasks.add_task(ner.run_async)
        return JSONResponse(
            status_code=200,
            content={
                "status": "success",
                "data": {
                    "task_id": task_id,
                    "message": "Successfully started knowledge generation from HTML sources as a background task."
                },
                "message": None
            }
        )
    except Exception as e:
        return JSONResponse(
            status_code=500,
            content={
                "status": "error",
                "message": f"Error starting HTML processing: {str(e)}",
                "data": None
            }
        )


@app.get("/generate_tags_from_csv")
def generate_tags_csv(background_tasks: BackgroundTasks):
    current_dir = os.path.dirname(os.path.abspath(__file__)) # src/app
    src_dir = os.path.dirname(current_dir) # src
    root_dir = os.path.dirname(src_dir) # project root

    datasources_path = os.path.join(src_dir, 'datalayer', 'datasources.yml')
    if not os.path.exists(datasources_path):
         datasources_path = os.path.join(root_dir, 'src', 'datalayer', 'datasources.yml')
    
    try:
        from services.Identity_retrival_for_csv import NameIdentityRetrievalForCsv
        ner = NameIdentityRetrievalForCsv(model_name=DEFAULT_MODEL_NAME, data_path=datasources_path)
        if not ner.neo4j_instance.graph:
             return JSONResponse(
                 status_code=503,
                 content={
                     "status": "error",
                     "message": "Neo4j connection not available.",
                     "data": None
                 }
             )
        
        task_id = str(uuid.uuid4())
        background_tasks.add_task(ner.run)
        return JSONResponse(
            status_code=200,
            content={
                "status": "success",
                "data": {
                    "task_id": task_id,
                    "message": "Successfully started knowledge generation from CSV sources as a background task."
                },
                "message": None
            }
        )
    except Exception as e:
        return JSONResponse(
            status_code=500,
            content={
                "status": "error",
                "message": f"Error starting CSV processing: {str(e)}",
                "data": None
            }
        )


# health check route
@app.get("/health")
def health_check():
    connected = False
    # Probe only explicitly configured connections; do not load inherited Aura
    # credentials or initialize a language model as a health-check side effect.
    uri, password = os.getenv("NEO4J_URI"), os.getenv("NEO4J_PASSWORD")
    if uri and password:
        try:
            from neo4j import GraphDatabase
            with GraphDatabase.driver(uri, auth=(os.getenv("NEO4J_USERNAME", "neo4j"), password),
                                      connection_timeout=1) as driver:
                driver.verify_connectivity()
                connected = True
        except Exception:
            pass
    return {"status": "healthy", "neo4j_connected": connected,
            "timestamp": datetime.now(timezone.utc).isoformat()}


if __name__ == '__main__':
    config_path = Path(__file__).with_name("config.yml")
    app_config = (utils.read_yaml_file(config_path) or {}) if config_path.is_file() else {}
    uvicorn.run(app, port=app_config.get("port", 8000), host=app_config.get("host", "127.0.0.1"))
