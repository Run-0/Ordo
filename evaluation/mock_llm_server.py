"""Local OpenAI-compatible mock server for zero-cost UI regression & concurrency benchmarks."""
from __future__ import annotations

from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import sys
import time


class MockOpenAIHandler(BaseHTTPRequestHandler):
    def log_message(self, fmt: str, *args) -> None:
        pass

    def _send_json(self, status: int, data: dict) -> None:
        raw = json.dumps(data, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)

    def _stream_sse(
        self,
        text: str,
        usage: dict,
        chunk_size: int = 24,
        delay_sec: float = 0.015,
        initial_delay_sec: float = 0.0,
    ) -> None:
        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream; charset=utf-8")
        self.send_header("Cache-Control", "no-cache")
        self.end_headers()
        if initial_delay_sec > 0:
            time.sleep(initial_delay_sec)
        for i in range(0, len(text), chunk_size):
            piece = text[i : i + chunk_size]
            frame = {
                "id": "chatcmpl-mock-stream",
                "object": "chat.completion.chunk",
                "choices": [{"index": 0, "delta": {"content": piece}, "finish_reason": None}],
            }
            self.wfile.write(f"data: {json.dumps(frame, ensure_ascii=False)}\n\n".encode("utf-8"))
            self.wfile.flush()
            if delay_sec > 0:
                time.sleep(delay_sec)
        end_frame = {
            "id": "chatcmpl-mock-stream",
            "object": "chat.completion.chunk",
            "choices": [{"index": 0, "delta": {}, "finish_reason": "stop"}],
            "usage": usage,
        }
        self.wfile.write(f"data: {json.dumps(end_frame, ensure_ascii=False)}\n\n".encode("utf-8"))
        self.wfile.write(b"data: [DONE]\n\n")
        self.wfile.flush()

    def do_GET(self) -> None:
        if self.path.endswith("/models"):
            self._send_json(200, {"data": [{"id": "gpt-4o-mini"}]})
            return
        self._send_json(404, {"error": {"message": "not found"}})

    def do_POST(self) -> None:
        length = int(self.headers.get("Content-Length", "0"))
        raw = self.rfile.read(length).decode("utf-8") if length > 0 else "{}"
        req = json.loads(raw)
        is_stream = bool(req.get("stream"))
        messages = req.get("messages") or []
        sys_text = " ".join(str(m.get("content") or "") for m in messages if m.get("role") == "system")
        user_text = " ".join(str(m.get("content") or "") for m in messages if m.get("role") == "user")
        all_text = sys_text + "\n" + user_text

        hold_lock = "BENCH_HOLD_LOCK" in all_text
        budget_mode = "BENCH_BUDGET" in all_text
        ttft_mode = "BENCH_TTFT_FAST" in all_text

        if hold_lock:
            time.sleep(0.35)

        # 1. AI Fact-check / Review
        if "verdict" in all_text or "事实与资料对照核查" in all_text:
            content = json.dumps(
                {
                    "verdict": "pass",
                    "summary": "正文核心数据与绑定资料完全一致，未发现编造数字或越界断言。",
                    "findings": [
                        {
                            "level": "pass",
                            "message": "封面点击率、收藏率与资料记录完全吻合。",
                        }
                    ],
                },
                ensure_ascii=False,
            )
            usage = (
                {"prompt_tokens": 5000, "completion_tokens": 2500, "total_tokens": 7500}
                if budget_mode
                else {"prompt_tokens": 200, "completion_tokens": 80, "total_tokens": 280}
            )
            self._send_json(
                200,
                {
                    "id": "chatcmpl-review",
                    "choices": [{"message": {"role": "assistant", "content": content}, "finish_reason": "stop"}],
                    "usage": usage,
                },
            )
            return

        # 2. AI Diagnose
        if '"coreConclusion"' in all_text or "coreConclusion" in all_text:
            src_ids = []
            try:
                parsed_u = json.loads(user_text)
                for s in parsed_u.get("sourcesSummary") or []:
                    if not s.get("used") and s.get("id"):
                        src_ids.append(s["id"])
                        break
            except Exception:
                pass
            content = json.dumps(
                {
                    "status": "diagnosed",
                    "directAnswer": "第一篇笔记因为标题直接给出具体动作和可量化收益，每100次展示约12人点进，且正文给了清晰步骤，所以收藏转化更突出。",
                    "coreConclusion": "开头痛点具体且给步骤的干货每100次展示约12人点进，远高于泛泛避坑类。",
                    "comparisons": [
                        {
                            "label": "标题具体度对比",
                            "detail": "高表现笔记写清了受众和3篇干货动作，偏弱笔记只写泛泛避坑指南。",
                        },
                        {
                            "label": "收藏转化对比",
                            "detail": "高表现笔记提供了可复用清单，收藏数达到偏弱笔记的5倍以上。",
                        },
                    ],
                    "concreteFixes": [
                        {
                            "area": "标题改写",
                            "beforeOrIssue": "泛泛避坑标题缺少具体数字与动作",
                            "suggestion": "改为「受众+具体数字+可感知结果」，如：独立开发冷启动前7天必做的3件小事。",
                        },
                        {
                            "area": "正文开头",
                            "beforeOrIssue": "背景铺垫过长导致跳出",
                            "suggestion": "前两行直接亮出实测对比数据，再展开操作清单。",
                        },
                    ],
                    "nextTopics": [
                        {
                            "title": "独立开发冷启动前7天必做的3件高回报小事",
                            "angle": "围绕冷启动清单拆解具体高频痛点与实测记录法",
                            "reason": "复用高收藏率的清单结构测试同类受众",
                            "estimatedMinutes": 35,
                            "sourceIds": src_ids,
                        },
                        {
                            "title": "如何把每篇发布数据沉淀成可复用经验规则卡",
                            "angle": "展示曝光到收藏三步复盘模板",
                            "reason": "承接运营复盘场景，适合收藏转发",
                            "estimatedMinutes": 30,
                            "sourceIds": src_ids,
                        },
                    ],
                    "suggestedRules": [
                        {
                            "rule": "标题控制在18字以内，必须包含具体动作数字与可验证收益。",
                            "evidence": "第一篇封面点击率11.7%高于第二篇6.6%",
                            "reason": "稳定提升首屏点击率",
                        }
                    ],
                    "staleRuleHints": [],
                },
                ensure_ascii=False,
            )
            usage = {"prompt_tokens": 360, "completion_tokens": 260, "total_tokens": 620}
            self._send_json(
                200,
                {
                    "id": "chatcmpl-diagnose",
                    "choices": [{"message": {"role": "assistant", "content": content}, "finish_reason": "stop"}],
                    "usage": usage,
                },
            )
            return

        # 3. Query expansion
        if "选择本机资料检索词" in all_text:
            content = json.dumps(
                {"query": "一人公司 内容运营 小红书", "queries": ["一人公司", "内容运营", "点击率"]},
                ensure_ascii=False,
            )
            self._send_json(
                200,
                {
                    "id": "chatcmpl-query",
                    "choices": [{"message": {"role": "assistant", "content": content}, "finish_reason": "stop"}],
                    "usage": {"prompt_tokens": 110, "completion_tokens": 30, "total_tokens": 140},
                },
            )
            return

        # 4. Selection refine (streaming)
        if "<selected_text>" in user_text:
            content = json.dumps(
                {
                    "status": "refined",
                    "replacement": "做一人公司内容运营别再靠灵感硬憋了，每周稳出3篇垂直干货才是核心打法。",
                    "changeSummary": "已将划选段落改写为更口语、更有钩子的开场表达",
                },
                ensure_ascii=False,
            )
            usage = {"prompt_tokens": 210, "completion_tokens": 90, "total_tokens": 300}
            if is_stream:
                self._stream_sse(content, usage, chunk_size=18, delay_sec=0.01)
            else:
                self._send_json(200, {"choices": [{"message": {"content": content}, "finish_reason": "stop"}], "usage": usage})
            return

        # 5. Full refine (streaming)
        if "<current_draft>" in user_text:
            content = json.dumps(
                {
                    "status": "refined",
                    "title": "一人公司如何用3篇垂直干货提升小红书点击率",
                    "body": (
                        "做一人公司内容运营，最怕东一榔头西一棒子。坚持每周固定输出 3 篇垂直痛点干货，才能稳定积累信任。\n\n"
                        "实测数据显示，开头 3 秒直接抛出反常识结论、把标题控制在 18 字以内，小红书封面点击率可从 4.2% 提升至 11.8%，单篇收藏率达到 9.5%。\n\n"
                        "每次发完记得把曝光、点击与收藏写进复盘表，沉淀成下一篇可直接复用的规则卡。"
                    ),
                    "changeSummary": "精简三段节奏并突出核心实测对比数据",
                },
                ensure_ascii=False,
            )
            usage = {"prompt_tokens": 240, "completion_tokens": 110, "total_tokens": 350}
            if is_stream:
                self._stream_sse(content, usage, chunk_size=22, delay_sec=0.01)
            else:
                self._send_json(200, {"choices": [{"message": {"content": content}, "finish_reason": "stop"}], "usage": usage})
            return

        # 6. Draft generation (streaming)
        used_ids = []
        chunk_id = ""
        src_title = "参考资料"
        try:
            parsed_u = json.loads(user_text)
            if parsed_u.get("retrieved"):
                used_ids = [parsed_u["retrieved"][0]["id"]]
                src_title = parsed_u["retrieved"][0].get("title", src_title)
            if parsed_u.get("retrievedChunks"):
                chunk_id = parsed_u["retrievedChunks"][0].get("chunkId", "")
        except Exception:
            pass
        content = json.dumps(
            {
                "status": "draft",
                "reason": "",
                "missing": [],
                "title": "一人公司如何用 3 篇垂直干货提升小红书点击率",
                "body": (
                    "一人公司做内容运营，最稳的增长方式不是日更水文，而是每周固定输出 3 篇垂直痛点干货，给出直接能抄作业的可复用模板[1]。\n\n"
                    "根据复盘实测，把标题严格控制在 18 字以内，并在正文开头 3 秒直接抛出反常识结论，小红书封面点击率可以从 4.2% 提升至 11.8%，单篇收藏率达到 9.5%。\n\n"
                    "建议从本周起先挑一个真实高频痛点拆成步骤清单，发布后对照数据表持续微调。"
                ),
                "usedSourceIds": used_ids,
                "citations": [
                    {
                        "ref": 1,
                        "chunkId": chunk_id or "chunk-0",
                        "sourceTitle": src_title,
                        "quote": "开头 3 秒给出反常识结论并将标题控制在 18 字以内，小红书封面点击率从 4.2% 提升至 11.8%",
                    }
                ],
                "cautions": ["发布前请人工复核目标平台最新排版规范"],
            },
            ensure_ascii=False,
        )
        usage = {"prompt_tokens": 300, "completion_tokens": 160, "total_tokens": 460}
        if is_stream:
            self._stream_sse(
                content,
                usage,
                chunk_size=36 if ttft_mode else 24,
                delay_sec=0.0 if ttft_mode else 0.015,
            )
        else:
            self._send_json(200, {"choices": [{"message": {"content": content}, "finish_reason": "stop"}], "usage": usage})


if __name__ == "__main__":
    port = int(sys.argv[1]) if len(sys.argv) > 1 else 18080
    server = ThreadingHTTPServer(("127.0.0.1", port), MockOpenAIHandler)
    print(f"Mock OpenAI server listening on 127.0.0.1:{port}", flush=True)
    server.serve_forever()
