# 多智能体调度器 - 7阶段工作流

from __future__ import annotations
import threading
import time

from agents.health_agent     import HealthAgent
from agents.frugal_agent     import FrugalAgent
from agents.psychology_agent import PsychologyAgent
from agents.host_agent       import HostAgent
from agents.recipe_agent     import RecipeAgent
from agents.shopping_agent   import ShoppingAgent

from core.blackboard     import Blackboard
from core.checklist      import ResolutionChecklist
from core.message_bus    import MessageBus, Message
from core.tracer         import StepTracer
from core.habit_tracker  import HabitTracker
from python.modules.agent_config import HOST_CHECKLIST_PROMPT_TEMPLATE
from core.constraint_checker import ConstraintChecker
from core.decision_matrix import DecisionMatrix
from core.critic import Critic


_PASS_KEYWORDS = ("PASS",)

# 黑板无损压缩提示词
_COMPRESS_PROMPT = """\
将以下多智能体辩论黑板内容整理为结构化摘要（500字以内）。
要求：无损保留所有已达成的共识、各方核心立场与让步情况、关键约束条件、已提出的食谱方向。

输出格式（严格遵守）：
【已达成共识】...
【健康顾问最新立场】...
【节约顾问最新立场】...
【心理顾问建议】...
【食谱初步方向】...
【未解决分歧】...

黑板内容：
{snapshot}
"""


def _is_pass(reply):
    stripped = reply.strip()
    return stripped.upper() == "PASS" or stripped.upper().startswith("PASS\n")


# 清理购物清单里LLM幻觉出来的元注释
def _sanitize_shopping_text(text):
    if not text:
        return text
    out_lines = []
    import re as _re
    for line in text.split("\n"):
        t = line.strip()
        if _re.match(r"^[【\[]?\s*系统提示", t):
            continue
        if "黑板内容" in t and ("完整呈现" in t or "已完整" in t):
            continue
        if _re.match(r"^[【\[]?\s*参考信息", t):
            continue
        out_lines.append(line)
    return "\n".join(out_lines).strip()


class Orchestrator:

    def __init__(self):
        self.health     = HealthAgent()
        self.frugal     = FrugalAgent()
        self.psychology = PsychologyAgent()
        self.host       = HostAgent()
        self.recipe     = RecipeAgent()
        self.shopping   = ShoppingAgent()

        self.blackboard = Blackboard()
        self.checklist  = ResolutionChecklist()
        self.bus        = MessageBus()
        self.tracer     = StepTracer()
        self.habits     = HabitTracker()
        self.checker    = ConstraintChecker()
        self.matrix     = DecisionMatrix()
        self.critic     = Critic(self.checker)

        self._status_cb = lambda t: None
        self._done_cb = lambda s: None
        self._token_cb = lambda a, t: None
        self._stream_end_cb = lambda a: None

        self._aborted = False

        # 当前用户角色（child / adult / elderly），由 _detect_user_role 在每次 run 开始时填充
        self.user_role = {
            "role": "elderly", "subject": "老人",
            "subject_address": "爷爷/奶奶", "relative_word": "长辈",
            "caretaker_relation": "孙辈",
        }

    @property
    def user_subject(self):
        return self.user_role.get("subject", "用户")

    @property
    def user_address(self):
        return self.user_role.get("subject_address", "您")

    # 按user_id判断是小孩/成人/老人
    def _detect_user_role(self, user_id=0):
        try:
            import python.modules.db as _user_db
            u = _user_db.get_user_by_id(user_id) if user_id else None
            if not u:
                users = _user_db.list_all_users()
                u = users[0] if users else None
            if u:
                return _user_db.classify_user_role(u.get("age"))
        except Exception:
            pass
        try:
            import python.modules.db as _user_db
            return _user_db.classify_user_role(30)
        except Exception:
            return {"role": "adult", "subject": "用户", "subject_address": "您",
                    "relative_word": "朋友", "caretaker_relation": "贴心朋友"}

    # 通知所有agent切换用户角色
    def _apply_user_role_to_agents(self):
        for agent in (self.health, self.frugal, self.psychology, self.host,
                      self.recipe, self.shopping):
            try:
                agent.set_user_role(self.user_role)
            except Exception:
                pass

    # ---

    def subscribe_bus(self, callback):
        self.bus.subscribe(callback)

    def set_status_callback(self, cb):
        self._status_cb = cb

    def set_done_callback(self, cb):
        self._done_cb = cb

    def set_token_callback(self, cb):
        self._token_cb = cb

    def set_stream_end_callback(self, cb):
        self._stream_end_cb = cb

    def abort(self):
        self._aborted = True

    @property
    def aborted(self):
        return self._aborted

    def run(self, user_input="", wish="",
            health_info="", spending_info="", psychology_info="",
            user_id=0):
        t = threading.Thread(
            target=self._run,
            args=(user_input, wish, health_info, spending_info, psychology_info, user_id),
            daemon=True,
        )
        t.start()

    # ---

    def _status(self, text):
        self._status_cb(text)

    def _publish(self, sender, content, round_num):
        self.bus.publish(Message(sender=sender, content=content, round_num=round_num))

    # 调agent，返回(回复, 是否pass)
    def _call_agent(self, agent, prompt, phase, action, round_num, stream_to_frontend=False):
        agent.trim_history(max_turns=2)   # 滑动窗口：仅保留最近2轮，腾出输出空间
        sid = self.tracer.agent_thinking(agent.name, phase, action, round_num=round_num)
        self._status(f"{agent.name} 正在思考...")

        full_reply = []
        for token in agent.respond(prompt):
            full_reply.append(token)
            if stream_to_frontend:
                self._token_cb(agent.name, token)

        reply_text = "".join(full_reply)
        passed     = _is_pass(reply_text)
        self.tracer.agent_done(sid, agent.name, reply_text, passed=passed)
        return reply_text, passed

    # 流式调agent，token推前端
    def _stream_agent(self, agent, prompt, phase, action, round_num):
        agent.trim_history(max_turns=2)   # 滑动窗口：仅保留最近2轮，腾出输出空间
        sid = self.tracer.agent_thinking(agent.name, phase, action, round_num=round_num)
        self._status(f"{agent.name} 正在生成...")

        # 流式长输出任务（matrix / recipe / shopping）给更大的 token 上限
        tokens = []
        for token in agent.respond(prompt, max_tokens=4096):
            tokens.append(token)
            self._token_cb(agent.name, token)

        text = "".join(tokens)
        self.tracer.agent_done(sid, agent.name, text)
        self._stream_end_cb(agent.name)   # 通知前端该 agent 的流结束
        return text

    def _compress_blackboard(self, round_num):
        snapshot = self.blackboard.snapshot()
        if len(snapshot) < 1200:
            return
        summary = self.host.call_once(
            _COMPRESS_PROMPT.format(snapshot=snapshot),
            temperature=0.1,
            max_tokens=700,
        )
        label = f"[第{round_num}轮辩论结束·黑板无损摘要]"
        self.blackboard.compress(f"{label}\n{summary}")

    def _evaluate_checklist(self, round_num):
        snapshot = self.blackboard.snapshot()
        prompt   = HOST_CHECKLIST_PROMPT_TEMPLATE.format(
            blackboard_snapshot=snapshot
        )
        raw  = self.host.call_once(prompt, temperature=0.2, max_tokens=600)
        self.checklist.update_from_json(raw)
        self.tracer.checklist_updated(
            round_num=round_num,
            satisfied=self.checklist.satisfied_count,
            total=self.checklist.total,
            all_done=self.checklist.all_satisfied,
        )

    # ---

    def _run(self, user_input="", wish="",
             health_info="", spending_info="", psychology_info="",
             user_id=0):
        try:
            self._reset_all()
            self._aborted = False

            # 探测当前用户身份
            self._current_user_id = user_id
            self.user_role = self._detect_user_role(user_id)
            self._apply_user_role_to_agents()

            # 切换 AI 画像到当前用户
            self.habits.set_user(user_id)

            # 解析输入
            if not wish:
                self._status("正在解析需求...")
                wish, health_info, spending_info, psychology_info = \
                    self._parse_natural_input(user_input)
            else:
                self._status("启动多智能体分析...")

            habit_summary = self.habits.summary_for_prompt()
            ctx = self._build_user_context(wish, health_info, spending_info, psychology_info)

            # 注入用户数据库基础信息（年龄/性别/BMI/个性化需求等）
            try:
                import python.modules.db as _user_db
                u = _user_db.get_user_by_id(user_id) if user_id else None
                if not u:
                    users = _user_db.list_all_users()
                    u = users[0] if users else None
                if u:
                    db_profile = _user_db.get_user_profile_for_agent(u["name"])
                    if db_profile and "未找到" not in db_profile:
                        role_tag = (
                            f"【用户角色】{self.user_role.get('subject_descriptor', self.user_subject)}"
                            f"（{self.user_role.get('role','adult')}），"
                            f"语气提示：{self.user_role.get('tone_note','')}"
                        )
                        ctx = f"{role_tag}\n【用户基础信息】{db_profile}\n\n" + ctx
            except Exception:
                pass

            if habit_summary:
                ctx = habit_summary + "\n\n" + ctx

            self.tracer.seed_user()

            # 约束条件设置
            self.tracer.phase_change("data_collect", "Step 0 · 数据采集与约束设置")
            self._status("正在采集健康档案与约束条件...")

            user_profile = {}
            user_needs = []
            try:
                import python.modules.db as _user_db
                users = _user_db.list_all_users()
                if users:
                    user_profile = dict(users[0])
                    raw_needs = user_profile.get("personalized_needs", [])
                    if isinstance(raw_needs, str):
                        import json as _json
                        try:
                            user_needs = _json.loads(raw_needs)
                        except Exception:
                            user_needs = [raw_needs] if raw_needs else []
                    else:
                        user_needs = raw_needs or []
            except Exception:
                pass

            # 设置约束检查器
            self.checker.set_user_constraints(user_profile, user_needs)

            self._publish("user", ctx, round_num=0)

            if self._aborted: return

            # Phase 1: 初始提案期
            self.tracer.phase_change("proposals", "Step 1 · 初始提案期")
            self._status("健康顾问正在制定提案...")

            subj = self.user_subject
            h_reply, _ = self._call_agent(
                self.health,
                prompt=f"请根据以下{subj}信息，提出你的健康饮食建议：\n\n{ctx}",
                phase="proposals", action="proposal", round_num=1,
            )
            self.blackboard.add("health", "proposal", h_reply)
            self._publish("health", h_reply, round_num=1)

            self._status("节约顾问正在制定方案...")
            f_reply, _ = self._call_agent(
                self.frugal,
                prompt=f"请根据以下{subj}信息，提出你的食材最大化利用建议（如何充分用尽每样食材、避免浪费）：\n\n{ctx}",
                phase="proposals", action="proposal", round_num=1,
            )
            self.blackboard.add("frugal", "proposal", f_reply)
            self._publish("frugal", f_reply, round_num=1)

            if self._aborted: return

            # Phase 2: 动态辩论（最多 4 轮）
            # 参与方：health + 节约(frugal) + psychology（第1轮起）+ recipe（第2轮起）
            self.tracer.phase_change("debate", "Step 2 · 动态辩论")
            prev_satisfied  = 0
            stagnant_rounds = 0

            for debate_round in range(1, 5):
                if self._aborted: break
                self._status(f"辩论第 {debate_round} 轮...")
                board = self.blackboard.snapshot()

                # 健康顾问
                h_reply, h_passed = self._call_agent(
                    self.health,
                    prompt=(
                        f"当前黑板状态：\n{board}\n\n"
                        f"节约顾问希望充分利用所有食材，但部分做法可能存在健康隐患，请表明立场或提出医学建议。"
                        f"若你认为当前状态已充分保护健康，请回复 PASS。"
                    ),
                    phase="debate", action="rebuttal", round_num=debate_round,
                )
                if not h_passed:
                    self.blackboard.add("health", "rebuttal", h_reply)
                    self._publish("health", h_reply, round_num=2)

                # 节约顾问
                board = self.blackboard.snapshot()
                f_reply, f_passed = self._call_agent(
                    self.frugal,
                    prompt=(
                        f"当前黑板状态：\n{board}\n\n"
                        f"健康顾问建议回避某些食材，但这会造成浪费。请从食材最大化利用角度出发，"
                        f"探讨能否通过调整烹饪方式（减盐、少油、换做法）让这些食材得到利用，而非丢弃。"
                        f"若你认为食材充分利用原则已被考虑，请回复 PASS。"
                    ),
                    phase="debate", action="rebuttal", round_num=debate_round,
                )
                if not f_passed:
                    self.blackboard.add("frugal", "rebuttal", f_reply)
                    self._publish("frugal", f_reply, round_num=2)

                # 心理顾问（第1轮起全程参与，强制发言）
                board = self.blackboard.snapshot()
                p_reply, _ = self._call_agent(
                    self.psychology,
                    prompt=(
                        f"当前辩论黑板：\n{board}\n\n"
                        f"请从情感和心理角度评论当前方案对{self.user_subject}的影响："
                        f"{self.user_subject}听到这些建议会有什么感受？"
                        f"哪些地方表达需要更温暖？请给出具体的情感关怀角度建议，不超过3句话。"
                    ),
                    phase="debate", action="intervene", round_num=debate_round,
                )
                self.blackboard.add("psychology", "compromise", p_reply)
                self._publish("psychology", p_reply, round_num=2)

                # 食谱顾问（第1轮起全程参与，强制发言）
                board = self.blackboard.snapshot()
                r_reply, _ = self._call_agent(
                    self.recipe,
                    prompt=(
                        f"当前辩论黑板：\n{board}\n\n"
                        f"请从食谱专业角度，提出1道具体菜肴名称和核心食材，"
                        f"既满足健康限制又充分利用食材避免浪费，用1-2句话说明理由。"
                    ),
                    phase="debate", action="proposal", round_num=debate_round,
                )
                self.blackboard.add("recipe", "proposal", r_reply)
                self._publish("recipe", r_reply, round_num=2)

                # 主持人点评（方案C：每轮简短裁判）
                board = self.blackboard.snapshot()
                host_comment = self.host.call_once(
                    f"辩论第{debate_round}轮黑板摘要：\n{board}\n\n"
                    f"用1-2句话点评本轮讨论进展，指出最关键的分歧或共识。不要输出表格，只需简短点评。",
                    temperature=0.3, max_tokens=800,
                )
                sid_h = self.tracer.agent_thinking("host", "debate", "summary", round_num=debate_round)
                self.tracer.agent_done(sid_h, "host", host_comment)
                self.blackboard.add("host", "summary", host_comment)
                self._publish("host", host_comment, round_num=2)

                self._publish("blackboard", self.blackboard.snapshot(), round_num=2)
                self._evaluate_checklist(debate_round)

                # 每2轮压缩一次黑板，防止后续 prompt 超长导致 Agent 卡死
                if debate_round % 2 == 0:
                    self._compress_blackboard(debate_round)

                if self.checklist.all_satisfied:
                    break

                current_satisfied = self.checklist.satisfied_count
                if current_satisfied <= prev_satisfied:
                    stagnant_rounds += 1
                else:
                    stagnant_rounds = 0
                prev_satisfied = current_satisfied

                # 连续2轮没进展就强制妥协
                if stagnant_rounds >= 2:
                    self._force_compromise(debate_round)
                    break

                if h_passed and f_passed:
                    break

            if self._aborted: return

            # Phase 3: 心理顾问最终介入
            self.tracer.phase_change("psychology", "Step 3 · 心理介入 / 强制妥协")
            self._status("心理顾问正在整合意见...")
            board = self.blackboard.snapshot()

            p_final, p_passed = self._call_agent(
                self.psychology,
                prompt=(
                    f"辩论已完成（黑板摘要仅供参考，禁止原文引用）：\n{board}\n\n"
                    f"请用你的固定结构直接输出：\n"
                    f"【辩论冲突焦点】→【情感层面裁定】→【综合执行建议】\n"
                    f"不要重复黑板中的技术细节，只从情感与心理角度进行原创仲裁，直接开始输出结构。"
                ),
                phase="psychology", action="compromise", round_num=3,
            )
            if not p_passed:
                self.blackboard.add("psychology", "compromise", p_final)
                self._publish("psychology", p_final, round_num=3)

            if self._aborted: return

            # Phase 3.5: 量化评分（各Agent打分）
            self.tracer.phase_change("scoring", "Step 3.5 · 量化评分")
            self._status("各专家正在为方案打分...")

            board = self.blackboard.snapshot()
            # 提取方案名
            proposals_prompt = (
                f"从以下辩论记录中提取所有已提出的具体菜品方案名称，"
                f"以JSON数组格式返回，如[\"番茄蛋花汤\",\"清炒芹菜\"]：\n\n{board[:1500]}"
            )
            raw_proposals = self.host.call_once(proposals_prompt, temperature=0.1, max_tokens=200)
            import json as _json
            try:
                _s = raw_proposals.find("[")
                _e = raw_proposals.rfind("]") + 1
                proposal_names = _json.loads(raw_proposals[_s:_e])
            except Exception:
                proposal_names = ["综合方案"]

            self.matrix = DecisionMatrix(user_conditions=user_needs if user_needs else None)

            for proposal in proposal_names[:3]:
                # HealthAgent打分
                try:
                    h_raw = self.health.call_once(
                        f"请为方案「{proposal}」打分(0-100)，返回JSON："
                        f'{{"营养均衡度":分数,"健康合规性":分数,"reasoning":"理由"}}\n'
                        f"参考：{board[:500]}", temperature=0.2, max_tokens=300)
                    _s = h_raw.find("{"); _e = h_raw.rfind("}") + 1
                    h_scores = _json.loads(h_raw[_s:_e])
                    self.matrix.add_score(proposal, "营养均衡度", float(h_scores.get("营养均衡度", 70)),
                                          evaluator="health", reasoning=str(h_scores.get("reasoning", "")))
                    self.matrix.add_score(proposal, "健康合规性", float(h_scores.get("健康合规性", 70)),
                                          evaluator="health")
                except Exception:
                    pass

                # FrugalAgent打分
                try:
                    f_raw = self.frugal.call_once(
                        f"请为方案「{proposal}」的食材利用率打分(0-100)，返回JSON："
                        f'{{"食材利用率":分数,"reasoning":"理由"}}', temperature=0.2, max_tokens=200)
                    _s = f_raw.find("{"); _e = f_raw.rfind("}") + 1
                    f_scores = _json.loads(f_raw[_s:_e])
                    self.matrix.add_score(proposal, "食材利用率", float(f_scores.get("食材利用率", 70)),
                                          evaluator="frugal", reasoning=str(f_scores.get("reasoning", "")))
                except Exception:
                    pass

                # PsychologyAgent打分
                try:
                    p_raw = self.psychology.call_once(
                        f"请为方案「{proposal}」的心理接受度打分(0-100)，返回JSON："
                        f'{{"心理接受度":分数,"reasoning":"理由"}}', temperature=0.2, max_tokens=200)
                    _s = p_raw.find("{"); _e = p_raw.rfind("}") + 1
                    p_scores = _json.loads(p_raw[_s:_e])
                    self.matrix.add_score(proposal, "心理接受度", float(p_scores.get("心理接受度", 70)),
                                          evaluator="psychology", reasoning=str(p_scores.get("reasoning", "")))
                except Exception:
                    pass

                # RecipeAgent打分
                try:
                    r_raw = self.recipe.call_once(
                        f"请为方案「{proposal}」的实操便捷度打分(0-100)，返回JSON："
                        f'{{"实操便捷度":分数,"reasoning":"理由"}}', temperature=0.2, max_tokens=200)
                    _s = r_raw.find("{"); _e = r_raw.rfind("}") + 1
                    r_scores = _json.loads(r_raw[_s:_e])
                    self.matrix.add_score(proposal, "实操便捷度", float(r_scores.get("实操便捷度", 70)),
                                          evaluator="recipe", reasoning=str(r_scores.get("reasoning", "")))
                except Exception:
                    pass

            # 生成量化矩阵并发布
            matrix_md = self.matrix.to_markdown()
            self.blackboard.add("host", "quant_matrix", matrix_md, intent="commit")
            self._publish("host", matrix_md, round_num=4)

            # Phase 4: 主持人决策矩阵（流式）
            self.tracer.phase_change("matrix", "Step 4 · 主持人决策矩阵")
            self._status("主持人正在撰写决策矩阵...")
            board = self.blackboard.snapshot()

            matrix_text = self._stream_agent(
                self.host,
                prompt=(
                    f"以下是辩论黑板（禁止原文转述，请自行提炼每格≤15字）：\n\n{board}\n\n"
                    f"按你的固定格式直接输出决策矩阵，第一行即为 ## 动态博弈追踪 Debate Log，不要任何前言。"
                ),
                phase="matrix", action="summary", round_num=4,
            )
            self.blackboard.add("host", "matrix", matrix_text)

            if self._aborted: return

            # Phase 5: 致用户的最终建议信（psychology）
            self.tracer.phase_change("letter", f"Step 5 · 致{self.user_subject}的最终建议")
            self._status("心理顾问正在执笔家书...")
            board = self.blackboard.snapshot()

            letter, _ = self._call_agent(
                self.psychology,
                prompt=(
                    f"辩论与总结已完成（黑板内容仅供参考，禁止引用任何顾问的原话）：\n{board}\n\n"
                    f"请直接以家书格式写信，要求：\n"
                    f"1. 第一行以称呼{self.user_subject}的名字或「{self.user_address}」开头，最后署名\n"
                    f"2. 融入3条具体可操作的生活建议（饮食、节约、情感各一条，每条≤80字）\n"
                    f"3. 全程用{self.user_role.get('caretaker_relation','贴心朋友')}的温暖口吻，"
                    f"不出现医学术语或任何顾问立场的转述\n"
                    f"直接开始写信，不要任何前言或解释。"
                ),
                phase="letter", action="letter", round_num=5,
            )
            self.blackboard.add("psychology", "letter", letter)
            self._publish("psychology", letter, round_num=5)

            if self._aborted: return

            # Phase 6: 食谱推荐（recipe 流式 → 多方评估）
            self.tracer.phase_change("recipes", "Step 6 · 食谱推荐")
            self._status("食谱顾问正在推荐食谱...")
            board = self.blackboard.snapshot()

            recipe_text = self._stream_agent(
                self.recipe,
                prompt=(
                    f"以下是辩论结果摘要（禁止重复其中内容，直接进入食谱输出）：\n\n{board}\n\n"
                    f"请按你的固定格式直接输出2-3道食谱，第一行即为【食谱1】菜名。"
                    f"所有食谱必须满足健康限制条件，无需在食谱前做任何说明或铺垫。"
                ),
                phase="recipes", action="proposal", round_num=6,
            )
            self.blackboard.add("recipe", "proposal", recipe_text)
            # 流式内容已通过 token/stream_end 推送前端，无需再 publish 避免重复

            # Health 评估食谱
            h_recipe, h_recipe_passed = self._call_agent(
                self.health,
                prompt=(
                    f"食谱顾问推荐了以下食谱：\n\n{recipe_text}\n\n"
                    f"请从医学角度验证是否符合{self.user_subject}的健康要求。若存在问题请具体指出；"
                    f"若完全符合，请回复 PASS。"
                ),
                phase="recipes", action="evaluate", round_num=6,
            )
            if not h_recipe_passed:
                self.blackboard.add("health", "evaluate", h_recipe)
                self._publish("health", h_recipe, round_num=6)

            # 节约顾问评估食谱食材利用率
            board = self.blackboard.snapshot()
            f_recipe, f_recipe_passed = self._call_agent(
                self.frugal,
                prompt=(
                    f"食谱顾问推荐了以下食谱：\n\n{recipe_text}\n\n"
                    f"当前黑板：\n{board}\n\n"
                    f"请从食材最大化利用角度评估：食谱中是否有食材只用了一部分而其余会被丢弃？"
                    f"能否追加做法把剩余部分也用掉？有无食材可以整体利用（皮、梗、骨等）？"
                    f"若食谱已充分利用每样食材，请回复 PASS。"
                ),
                phase="recipes", action="evaluate", round_num=6,
            )
            if not f_recipe_passed:
                self.blackboard.add("frugal", "evaluate", f_recipe)
                self._publish("frugal", f_recipe, round_num=6)

            # 若有异议，recipe 修正
            if not h_recipe_passed or not f_recipe_passed:
                board = self.blackboard.snapshot()
                self._status("食谱顾问正在根据反馈修正食谱...")
                revision_text = self._stream_agent(
                    self.recipe,
                    prompt=(
                        f"收到修改意见，请直接输出修正后的完整食谱（格式不变，第一行即为【食谱1】）：\n\n{board}\n\n"
                        f"不需要解释修改原因，直接开始输出食谱。"
                    ),
                    phase="recipes", action="compromise", round_num=6,
                )
                self.blackboard.add("recipe", "compromise", revision_text)

            # 自动保存推荐食谱为 planned meal_record
            try:
                import json as _json
                from datetime import datetime as _dt
                import python.modules.db as _user_db
                users = _user_db.list_all_users()
                user_name = users[0]["name"] if users else "default"
                # 获取最终食谱文本
                final_recipe = self.blackboard.get_latest_by_agent("recipe")
                if final_recipe:
                    _recipe_text = final_recipe.content
                    # 简单提取食谱中的中文食材名
                    import re as _re
                    _food_pattern = _re.findall(r'[\u4e00-\u9fa5]{2,6}(?:（\d+[g克ml毫升]）)?', _recipe_text)
                    _foods = list(dict.fromkeys(f.split('（')[0] for f in _food_pattern[:20]))
                    _user_db.add_meal_record(
                        user_name=user_name,
                        meal_type="lunch",
                        foods=_json.dumps(_foods, ensure_ascii=False),
                        source="agent",
                        status="planned"
                    )
            except Exception as e:
                print(f"[Orchestrator] 保存meal_record失败: {e}")

            if self._aborted: return

            # Phase 6.5: 反思层（约束检查 + 冲突检测）
            self.tracer.phase_change("reflection", "Step 6.5 · 反思层检查")
            self._status("反思层正在检查约束与冲突...")

            final_recipe_entry = self.blackboard.get_latest_by_agent("recipe")
            _recipe_for_check = final_recipe_entry.content if final_recipe_entry else recipe_text

            critique_result = self.critic.critique(
                recipe_text=_recipe_for_check,
                blackboard_snapshot=self.blackboard.snapshot(),
                host_agent=self.host
            )

            # 广播反思结果
            critique_summary = critique_result.constraint_summary
            if critique_result.cross_agent_conflicts:
                critique_summary += "\n\nAgent间冲突：\n" + "\n".join(
                    f"· {c}" for c in critique_result.cross_agent_conflicts
                )
            self.blackboard.add("system", "constraint_check", critique_summary, intent="refine")
            self._publish("system", f"[反思层检查结果]\n{critique_summary}", round_num=6)

            # 如果不通过且未超最大重做轮数，触发重做
            if not critique_result.overall_passed:
                self._status("反思层发现问题，食谱顾问正在重做...")
                rework_hints = [item.rework_hint for item in critique_result.items
                                if not item.passed and item.rework_hint]
                if rework_hints:
                    rework_prompt = (
                        f"反思层发现以下问题，请修正食谱：\n"
                        + "\n".join(f"· {h}" for h in rework_hints)
                        + f"\n\n当前黑板：\n{self.blackboard.snapshot()[:800]}\n\n"
                        f"请直接输出修正后的完整食谱，第一行即为【食谱1】菜名。"
                    )
                    rework_text = self._stream_agent(
                        self.recipe, prompt=rework_prompt,
                        phase="reflection", action="rework", round_num=6,
                    )
                    self.blackboard.add("recipe", "compromise", rework_text, intent="refine")

            # Phase 7: 购物清单（shopping 流式 → frugal 评估）
            self.tracer.phase_change("shopping", "Step 7 · 购物清单")
            self._status("购物助手正在生成购物清单...")
            board = self.blackboard.snapshot()

            shopping_text = self._stream_agent(
                self.shopping,
                prompt=(
                    "=== 参考信息（仅供阅读，禁止复述）===\n"
                    + board + "\n"
                    "=== 参考信息结束 ===\n\n"
                    "现在请你（购物规划师）直接输出本周采购清单。\n"
                    "严格要求：\n"
                    "1. 第一行必须是「【蔬菜类】」这种全角中括号的分类标题，禁止任何前言、说明、系统提示或元注释\n"
                    "2. 禁止输出「系统提示」「黑板内容」「参考信息」等任何带括号的元描述\n"
                    "3. 严格按照系统提示词要求的固定结构：【蔬菜类】 / 【肉蛋水产类】 / 【调味料类】 / 【主食杂粮类】 四个分类\n"
                    "4. 每个分类下用「- 食材名 | 总用量 | 参考单价 | 小计 | 可替代品」列出食材\n"
                    "5. 结尾给出 **预计总费用**：X 元，最后加 🛒"
                ),
                phase="shopping", action="proposal", round_num=7,
            )
            # 兜底清洗：去掉 LLM 偶尔幻觉出的"系统提示"行
            shopping_text = _sanitize_shopping_text(shopping_text)
            self.blackboard.add("shopping", "proposal", shopping_text)

            # 节约顾问审核购物清单（食材利用视角）
            f_shop, f_shop_passed = self._call_agent(
                self.frugal,
                prompt=(
                    f"购物助手生成了以下清单：\n\n{shopping_text}\n\n"
                    f"请从食材最大化利用角度审核：清单中有哪些食材购买量超出实际需要可能导致变质浪费？"
                    f"有哪些食材如果买了只用一部分、其余很可能被扔掉？"
                    f"请建议如何调整采购数量，或提出让剩余食材得到二次利用的方案。"
                    f"若清单已合理规划食材用量，请回复 PASS。"
                ),
                phase="shopping", action="evaluate", round_num=7,
            )
            if not f_shop_passed:
                self.blackboard.add("frugal", "evaluate", f_shop)
                self._publish("frugal", f_shop, round_num=7)

                # Shopping 根据节俭顾问意见优化清单
                board = self.blackboard.snapshot()
                self._status("购物助手正在优化购物清单...")
                final_shopping = self._stream_agent(
                    self.shopping,
                    prompt=(
                        "节约顾问意见：" + f_shop + "\n\n"
                        "请直接输出优化后的完整购物清单。严格要求：\n"
                        "1. 第一行必须是「【蔬菜类】」全角中括号的分类标题\n"
                        "2. 禁止输出任何前言、说明、系统提示等元注释\n"
                        "3. 严格按四个分类：【蔬菜类】 / 【肉蛋水产类】 / 【调味料类】 / 【主食杂粮类】\n"
                        "4. 不需要解释修改原因\n\n"
                        "=== 参考信息（仅供阅读，禁止复述）===\n"
                        + board + "\n=== 参考信息结束 ==="
                    ),
                    phase="shopping", action="final", round_num=7,
                )
                final_shopping = _sanitize_shopping_text(final_shopping)
                self.blackboard.add("shopping", "final", final_shopping)

            if self._aborted:
                self._status("分析已中断")
                self._done_cb("aborted")
                return

            self._status("分析完成")
            self._extract_and_save_habits(user_input, ctx)
            self._done_cb("done")

        except Exception as e:
            if self._aborted:
                self._status("分析已中断")
                self._done_cb("aborted")
            else:
                self._status(f"错误：{e}")
                self._done_cb("error")

    # ---

    def _force_compromise(self, round_num):
        self._status("检测到僵局，主持人介入...")
        board = self.blackboard.snapshot()
        unsatisfied = self.checklist.get_unsatisfied()

        force_prompt = self.host.call_once(
            f"辩论陷入僵局，以下共识条目未满足：{unsatisfied}\n"
            f"黑板内容：\n{board}\n\n"
            f"请分别向健康顾问和节约顾问各提一个定向问题，促使双方让步。"
            f"格式：\n给健康顾问：...\n给节约顾问：...",
            temperature=0.3, max_tokens=400,
        )

        h_q = f_q = force_prompt
        if "给健康顾问：" in force_prompt and "给节约顾问：" in force_prompt:
            parts = force_prompt.split("给节约顾问：")
            h_q = parts[0].replace("给健康顾问：", "").strip()
            f_q = parts[1].strip()

        sid = self.tracer.agent_thinking("host", "debate", "compromise", round_num=round_num)
        self.tracer.agent_done(sid, "host", force_prompt)
        self._publish("blackboard", f"[主持人强制介入]\n{force_prompt}", round_num=2)

        h_reply, h_passed = self._call_agent(
            self.health,
            prompt=f"主持人要求你回答：{h_q}\n请作出妥协性回应。",
            phase="debate", action="compromise", round_num=round_num,
        )
        if not h_passed:
            self.blackboard.add("health", "compromise", h_reply)
            self._publish("health", h_reply, round_num=2)

        f_reply, f_passed = self._call_agent(
            self.frugal,
            prompt=f"主持人要求你回答：{f_q}\n请作出妥协性回应。",
            phase="debate", action="compromise", round_num=round_num,
        )
        if not f_passed:
            self.blackboard.add("frugal", "compromise", f_reply)
            self._publish("frugal", f_reply, round_num=2)

    # ---

    def _parse_natural_input(self, text):
        prompt = (
            "请从以下用户输入中提取四类信息，以 JSON 格式返回，不要其他文字：\n\n"
            f"用户输入：{text}\n\n"
            "返回格式：\n"
            '{"wish": "今日愿望/需求", "health_info": "身体状况/病史（若无则空字符串）", '
            '"spending_info": "消费/预算情况（若无则空字符串）", '
            '"psychology_info": "心理/情绪状态（若无则空字符串）"}'
        )
        raw = self.host.call_once(prompt, temperature=0.1, max_tokens=400)
        try:
            start = raw.find("{")
            end   = raw.rfind("}") + 1
            data  = __import__("json").loads(raw[start:end])
            return (
                data.get("wish", text),
                data.get("health_info", ""),
                data.get("spending_info", ""),
                data.get("psychology_info", ""),
            )
        except Exception:
            return text, "", "", ""

    def _extract_and_save_habits(self, user_input, full_ctx):
        blackboard_snapshot = self.blackboard.snapshot()
        prompt = (
            f"请从以下对话内容中提取用户（{self.user_subject}）的饮食习惯和语言风格，"
            "以 JSON 格式返回，不要其他文字：\n\n"
            f"用户输入：{user_input}\n\n黑板摘要（节选）：{blackboard_snapshot[:800]}\n\n"
            "返回格式：\n"
            '{"likes": ["具体食材或菜式"], "dislikes": [], "restrictions": ["饮食禁忌如低盐"], '
            '"budget_preference": "经济实惠/适中/品质优先 三选一或空字符串", '
            '"language_notes": ["用户语言偏好备注，如口语化、喜欢简短建议等"]}'
        )
        try:
            raw = self.host.call_once(prompt, temperature=0.1, max_tokens=500)
            start = raw.find("{")
            end   = raw.rfind("}") + 1
            data  = __import__("json").loads(raw[start:end])
            self.habits.update_from_extraction(data)
        except Exception:
            pass

    # 收集所有Agent工具调用记录
    def collect_tool_trace(self):
        agents = {
            "health": self.health, "frugal": self.frugal,
            "psychology": self.psychology, "host": self.host,
            "recipe": self.recipe, "shopping": self.shopping,
        }
        trace = {"agents": {}, "summary": {"total_tool_calls": 0, "total_kb_sources": 0, "all_sources": []}}
        all_sources = set()
        for name, agent in agents.items():
            tool_results = agent.get_tool_results()
            data_sources = agent.get_data_sources()
            trace["agents"][name] = {
                "tool_calls": [
                    {"tool": tr["tool"], "args": {k: str(v)[:100] for k, v in tr.get("args", {}).items()},
                     "timestamp": tr.get("timestamp", 0)}
                    for tr in tool_results
                ],
                "data_sources": data_sources,
                "tool_count": len(tool_results),
                "source_count": len(data_sources),
            }
            trace["summary"]["total_tool_calls"] += len(tool_results)
            trace["summary"]["total_kb_sources"] += len(data_sources)
            all_sources.update(data_sources)
        trace["summary"]["all_sources"] = sorted(all_sources)
        return trace

    def _reset_all(self):
        self.blackboard.clear()
        self.checklist.reset()
        self.checker.reset()
        self.matrix.reset()
        self.tracer.reset()
        for agent in (self.health, self.frugal, self.psychology, self.host,
                      self.recipe, self.shopping):
            agent.reset_history()
            agent._reset_all_tools()

    @staticmethod
    def _build_user_context(wish, health_info, spending_info, psychology_info):
        parts = [f"【今日愿望】{wish}"]
        if health_info:
            parts.append(f"【身体状况】{health_info}")
        if spending_info:
            parts.append(f"【消费情况】{spending_info}")
        if psychology_info:
            parts.append(f"【心理状态】{psychology_info}")
        return "\n".join(parts)
