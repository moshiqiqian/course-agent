"""选课 Agent 的 LangGraph 流程：

    用户提问 → [agent 节点：DeepSeek 决定调用哪个工具] → [tools 节点：执行确定性计算]
             ↑______________________________________________|   （直到不再调用工具）
             → 输出：一段简短结论 + 工具产出的结构化表格
"""

from __future__ import annotations

import os

from langchain_core.messages import AIMessage, HumanMessage, SystemMessage, ToolMessage
from langchain_openai import ChatOpenAI
from langgraph.graph import END, START, MessagesState, StateGraph
from langgraph.prebuilt import ToolNode

from ..models import StudentProfile
from .tools import build_tools

SYSTEM_PROMPT = """你是西南民族大学的选课规划助手，帮学生查学分、排课、解释培养方案。

必须遵守：
1. 学分、缺课、规划一律调用工具得到，自己不算、不编数字。
2. 回答格式固定：
   - 问学分、能不能毕业、还差什么 → 调用 get_credit_summary。表格由界面显示，你只写 1～3 句结论（先说还差多少，再点出要注意的）。
   - 问下学期选什么课 → 调用 suggest_next_semester，你写 1～3 句结论，表格由界面显示。
   - 要四年规划、大四少课、平均分布、每学期轻松、学分上限 → 把要求转成参数调用 plan_four_years，你说明按什么要求排、有什么取舍。
   - 问培养方案规定 → 调用 search_rules，用原文回答，每条结论后注明（培养方案第X页）。原文没写的就说「培养方案没写，建议问教务或辅导员」，不要猜。
3. 不要把工具已经给出的表格再用文字或 markdown 表格重复一遍。
4. 如果工具提示有没通过的课，要主动问：「XX 没通过，补考过了吗？要不要加入下学期计划？」
5. 通识选修不计入每学期选课学分，单独说。
6. 用中文，简洁，不客套。
"""


def make_llm() -> ChatOpenAI:
    key = os.getenv("DEEPSEEK_API_KEY")
    if not key:
        raise RuntimeError("没有配置 DEEPSEEK_API_KEY，请在 backend/.env 里填写")
    return ChatOpenAI(
        model=os.getenv("DEEPSEEK_MODEL", "deepseek-chat"),
        base_url=os.getenv("DEEPSEEK_BASE_URL", "https://api.deepseek.com"),
        api_key=key,
        temperature=0.2,
        timeout=60,
    )


def build_graph(profile: StudentProfile | None, program: str, grade: int, llm=None):
    tools = build_tools(profile, program, grade)
    model = (llm or make_llm()).bind_tools(tools)

    def agent(state: MessagesState):
        return {"messages": [model.invoke([SystemMessage(SYSTEM_PROMPT), *state["messages"]])]}

    def route(state: MessagesState):
        last = state["messages"][-1]
        return "tools" if isinstance(last, AIMessage) and last.tool_calls else END

    g = StateGraph(MessagesState)
    g.add_node("agent", agent)
    g.add_node("tools", ToolNode(tools))
    g.add_edge(START, "agent")
    g.add_conditional_edges("agent", route, ["tools", END])
    g.add_edge("tools", "agent")
    return g.compile()


def chat(history: list[dict], profile: StudentProfile | None, program: str, grade: int, llm=None) -> dict:
    """history: [{role: user|assistant, content}]，返回 {answer, blocks, steps}。"""
    msgs = [HumanMessage(m["content"]) if m["role"] == "user" else AIMessage(m["content"]) for m in history]
    graph = build_graph(profile, program, grade, llm)
    out = graph.invoke({"messages": msgs}, {"recursion_limit": 12})
    new = out["messages"][len(msgs):]
    blocks, steps = [], []
    for m in new:
        if isinstance(m, AIMessage) and m.tool_calls:
            steps += [{"tool": tc["name"], "args": tc["args"]} for tc in m.tool_calls]
        if isinstance(m, ToolMessage) and m.artifact:
            blocks.append(m.artifact)
    answer = next((m.content for m in reversed(new) if isinstance(m, AIMessage) and m.content), "")
    return {"answer": answer, "blocks": blocks, "steps": steps}
