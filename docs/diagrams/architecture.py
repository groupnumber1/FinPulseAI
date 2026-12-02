"""FinPulseAI architecture diagram (diagrams-as-code).

Re-draw after a change to the system:
    uv run python docs/diagrams/architecture.py      # needs Graphviz (brew install graphviz)

Writes docs/images/architecture.png. Icons come from the `diagrams` library;
services it has no icon for use the tiles in docs/diagrams/icons/.
"""
from pathlib import Path

from diagrams import Cluster, Diagram, Edge
from diagrams.custom import Custom
from diagrams.onprem.workflow import Airflow
from diagrams.programming.framework import Fastapi
from diagrams.saas.analytics import Snowflake

HERE = Path(__file__).resolve().parent
ICON = HERE / "icons"
OUT = HERE.parent / "images" / "architecture"

BG, INK, MUTED, LINE = "#1E2227", "#F1F5F9", "#94A3B8", "#CBD5E1"


def frame(color, fill="#252A31", dashed=False):
    return {"bgcolor": fill, "pencolor": color, "fontcolor": INK, "fontsize": "13",
            "fontname": "Helvetica-Bold", "style": "rounded,dashed" if dashed else "rounded",
            "penwidth": "1.6", "labeljust": "l", "margin": "18"}


def icon(name, label):
    return Custom(label, str(ICON / f"{name}.png"))


def flow(label="", color=LINE, style="solid"):
    return Edge(label=label, color=color, fontcolor=MUTED, fontsize="11", style=style, penwidth="1.4")


graph = {"bgcolor": BG, "pad": "0.6", "nodesep": "0.55", "ranksep": "1.1", "fontcolor": INK,
         "fontname": "Helvetica", "splines": "spline", "compound": "true"}
node = {"fontcolor": INK, "fontsize": "12", "fontname": "Helvetica"}

with Diagram("", filename=str(OUT), outformat="png", show=False, direction="LR",
             graph_attr=graph, node_attr=node):
    investors = icon("investors", "Everyday investors\nbrowser")
    team = icon("team", "Team\nadmin only")

    with Cluster("Data sources", graph_attr=frame("#64748B")):
        sec = icon("sec", "SEC EDGAR\n10-K · 10-Q · XBRL")
        yahoo = icon("yahoo", "Yahoo Finance\ndaily prices")
        tavily = icon("tavily", "Tavily\nnews search")

    with Cluster("AWS EC2  ·  t3.xlarge  ·  Elastic IP  ·  Docker Compose",
                 graph_attr=frame("#FF9900", fill="#22262C", dashed=True)):
        with Cluster("Pipeline  ·  weekdays after market close", graph_attr=frame("#017CEE")):
            airflow = Airflow("Airflow DAG\nextract → validate → load")
            dbt = icon("dbt", "dbt build\n18 models · 134 tests")
            golden = icon("golden", "Golden facts\n61 SEC figures")

        with Cluster("Backend  ·  sign-in · spend cap", graph_attr=frame("#009688")):
            api = Fastapi("FastAPI\nREST API")
            agents = icon("langgraph", "Verdict pipeline\nBull · Bear · Judge ×5\nVerifier")
            tools = icon("tools", "Read-only tools\nSQL · RAG · MCP")

        with Cluster("Frontend", graph_attr=frame("#FF4B4B")):
            app = icon("streamlit", "Streamlit app\nchat · cards · voice")

        with Cluster("Public  ·  HTTPS 443", graph_attr=frame("#22C55E")):
            caddy = icon("caddy", "Caddy\nTLS proxy")

    with Cluster("Snowflake", graph_attr=frame("#29B5E8")):
        raw = Snowflake("RAW\nfilings · prices · news")
        marts = Snowflake("Star schema\nmarts · risk vectors")
        appdb = Snowflake("APP\nsaved cards · usage log")

    with Cluster("AI services", graph_attr=frame("#D97757")):
        claude = icon("claude", "Claude Haiku\nAnthropic API")
        gradium = icon("gradium", "Gradium\nspeech to text")
        langsmith = icon("langsmith", "LangSmith\ntraces")

    # data in
    [sec, yahoo, tavily] >> flow("fetch") >> airflow
    airflow >> flow("MERGE", "#29B5E8") >> raw
    airflow >> dbt >> golden
    raw >> flow("dbt build", "#29B5E8") >> marts

    # answers out
    investors >> flow("HTTPS", "#22C55E") >> caddy >> app
    app >> flow("REST") >> api
    api >> agents
    api >> tools
    tools >> flow("SELECT", "#29B5E8") >> marts
    agents >> flow("saved cards", "#29B5E8") >> appdb
    agents >> flow("LLM", "#D97757") >> claude
    api >> flow("voice", "#D97757") >> gradium
    agents >> flow("traces", "#D97757", "dashed") >> langsmith

    # admin
    team >> flow("SSH tunnel", MUTED, "dashed") >> airflow
