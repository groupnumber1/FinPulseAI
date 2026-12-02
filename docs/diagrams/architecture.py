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


def step(label, color=LINE):
    """A numbered step of the walk-through: brighter, bold label."""
    return Edge(label=label, color=color, fontcolor=INK, fontsize="12.5",
                fontname="Helvetica-Bold", penwidth="1.8")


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

    # Steps 1-4: data in, on a schedule (weekdays after market close)
    sec >> step("1  fetch") >> airflow
    [yahoo, tavily] >> flow() >> airflow
    airflow >> step("2  MERGE", "#29B5E8") >> raw
    airflow >> step("3  dbt") >> dbt
    raw >> flow("dbt build", "#29B5E8") >> marts
    dbt >> step("4  check") >> golden

    # Steps 5-10: a question, live
    investors >> step("5  HTTPS", "#22C55E") >> caddy >> app
    app >> step("6  REST") >> api
    api >> step("7  verdict") >> agents
    api >> flow() >> tools
    tools >> step("8  SELECT", "#29B5E8") >> marts
    agents >> step("9  LLM", "#D97757") >> claude
    agents >> step("10  save card", "#29B5E8") >> appdb
    api >> flow("voice", "#D97757") >> gradium
    agents >> flow("traces", "#D97757", "dashed") >> langsmith

    # admin
    team >> flow("SSH tunnel", MUTED, "dashed") >> airflow
