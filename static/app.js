/* 客服工单智能处理平台 · 前端逻辑（Vue3 + Element Plus，无构建，直接由 FastAPI 静态托管） */
const { createApp } = Vue;

const STATUS = { new: "待受理", assigned: "已分派", processing: "处理中", waiting_customer: "待客户确认", closed: "已关闭", escalated: "已升级" };
const STATUS_TYPE = { new: "info", assigned: "", processing: "primary", waiting_customer: "warning", closed: "success", escalated: "danger" };
const CATEGORY = { refund: "退款", exchange: "退换", logistics: "物流", quality: "质量", invoice: "发票", other: "其他" };
const PRIORITY = { low: "低", normal: "中", medium: "中", high: "高", urgent: "紧急" };
const PRIORITY_TYPE = { low: "info", normal: "", medium: "", high: "warning", urgent: "danger" };
const DECISION = { auto: "自动回复", suggest: "建议人工", escalate: "转人工" };
const DECISION_TYPE = { auto: "success", suggest: "", escalate: "danger" };
const EMOTION = { positive: "正面", neutral: "中性", negative: "负面" };
const TRANSITIONS = {
  new: ["assigned", "processing", "escalated", "closed"],
  assigned: ["processing", "escalated", "closed"],
  processing: ["waiting_customer", "escalated", "closed"],
  waiting_customer: ["processing", "closed"],
  escalated: ["processing", "closed"],
  closed: [],
};

const vm = createApp({
  data() {
    return {
      token: localStorage.getItem("ta_token") || "",
      user: JSON.parse(localStorage.getItem("ta_user") || "null"),
      health: { llm: false },
      loginForm: { username: "", password: "", name: "" },
      registerMode: false,
      loginLoading: false,
      demoUsers: [
        { label: "客服 · 小周（处理工单）", username: "kefu01" },
        { label: "主管 · 王主管（报表/分派）", username: "zhuguan" },
        { label: "客户 · 小林（提交工单）", username: "xiaolin" },
      ],
      view: "board",
      STATUS, STATUS_TYPE, CATEGORY, PRIORITY, PRIORITY_TYPE, DECISION, DECISION_TYPE, EMOTION,
      filters: { status: "", category: "", priority: "", q: "", mine: false, page: 1, pageSize: 10 },
      tickets: [], total: 0, loadingTickets: false,
      overview: {}, daily: [],
      drawer: false, current: null,
      suggestion: null, suggestLoading: false, replyText: "",
      staffUsers: [], assigneeTo: null,
      createVisible: false, creating: false,
      createForm: { title: "", content: "", order_no: "", amount: null },
      rateVisible: false, rating: 5, rateComment: "",
      kbQuery: "", kbHits: [], docs: [],
    };
  },
  computed: {
    isStaff() { return this.user && (this.user.role === "agent" || this.user.role === "supervisor"); },
    isSupervisor() { return this.user && this.user.role === "supervisor"; },
    roleText() { return { customer: "客户", agent: "客服", supervisor: "主管" }[this.user?.role] || ""; },
    menus() {
      const list = [{ key: "board", label: "工单工作台", icon: "▤", hint: "" }];
      if (this.isStaff) list.push({ key: "report", label: "运营报表", icon: "◫", hint: "AI 效果与业务指标" });
      if (this.isStaff) list.push({ key: "kb", label: "知识库", icon: "◈", hint: "检索质量自检" });
      return list;
    },
    currentMenu() {
      return this.menus.find((m) => m.key === this.view) || { label: "", hint: "" };
    },
    statCards() {
      const o = this.overview;
      return [
        { label: "工单总量", value: o.total ?? 0, hint: "累计受理" },
        { label: "待处理", value: o.open ?? 0, hint: "未关闭工单" },
        { label: "自动解决率", value: this.percent(o.auto_resolve_rate), hint: "无人工回复即结案" },
        { label: "AI 建议采纳率", value: this.percent(o.adopt_rate), hint: `建议 ${o.suggest_count ?? 0} 次` },
      ];
    },
    nextStatuses() {
      if (!this.current) return [];
      if (!this.isStaff) {
        return this.current.status === "waiting_customer" ? ["closed"] : [];
      }
      return (TRANSITIONS[this.current.status] || []).filter((s) => s !== "assigned");
    },
    maxDaily() {
      return Math.max(1, ...this.daily.map((d) => Math.max(d.created, d.closed)));
    },
  },
  methods: {
    fmt(iso) { return iso ? String(iso).replace("T", " ").slice(5, 16) : "—"; },
    percent(rate) { return ((rate || 0) * 100).toFixed(1) + "%"; },
    pct(v, max) { return Math.max(5, Math.min(100, ((v || 0) / (max || 1)) * 100)) + "%"; },
    maxOf(obj) { return Math.max(1, ...Object.values(obj || {})); },

    async api(path, options = {}) {
      const headers = Object.assign({ "Content-Type": "application/json" }, options.headers || {});
      if (this.token) headers.Authorization = "Bearer " + this.token;
      const res = await fetch(path, Object.assign({}, options, { headers }));
      const text = await res.text();
      let data = null;
      try { data = text ? JSON.parse(text) : null; } catch (e) { data = { detail: text }; }
      if (res.status === 401) { this.logout(); throw new Error("登录已过期"); }
      if (!res.ok) {
        const msg = (data && data.detail) || ("请求失败 " + res.status);
        this.$message.error(typeof msg === "string" ? msg : JSON.stringify(msg));
        throw new Error(typeof msg === "string" ? msg : "请求失败");
      }
      return data;
    },

    fillDemo(d) { this.loginForm.username = d.username; this.loginForm.password = "123456"; },

    async submitLogin() {
      if (!this.loginForm.username || !this.loginForm.password) return this.$message.warning("请输入用户名和密码");
      this.loginLoading = true;
      try {
        const path = this.registerMode ? "/api/auth/register" : "/api/auth/login";
        const body = this.registerMode
          ? { username: this.loginForm.username, password: this.loginForm.password, name: this.loginForm.name || this.loginForm.username }
          : { username: this.loginForm.username, password: this.loginForm.password };
        const data = await this.api(path, { method: "POST", body: JSON.stringify(body) });
        this.token = data.token;
        this.user = data.user;
        localStorage.setItem("ta_token", data.token);
        localStorage.setItem("ta_user", JSON.stringify(data.user));
        this.$message.success("欢迎，" + data.user.name);
        this.afterLogin();
      } catch (e) { /* api() 已提示 */ } finally { this.loginLoading = false; }
    },

    logout() {
      this.token = ""; this.user = null; this.tickets = []; this.current = null;
      localStorage.removeItem("ta_token"); localStorage.removeItem("ta_user");
      this.view = "board";
    },

    async afterLogin() {
      this.loadHealth();
      this.loadTickets(1);
      if (this.isStaff) { this.loadOverview(); this.loadDaily(); this.loadStaffUsers(); }
    },

    switchView(key) {
      this.view = key;
      if (key === "report") { this.loadOverview(); this.loadDaily(); }
      if (key === "kb") this.loadDocs();
    },

    async loadHealth() {
      try { this.health = await this.api("/health"); } catch (e) { /* 忽略 */ }
    },

    async loadOverview() {
      if (!this.isStaff) return;
      try { this.overview = await this.api("/api/stats/overview"); } catch (e) { /* 忽略 */ }
    },

    async loadDaily() {
      if (!this.isStaff) return;
      try { this.daily = await this.api("/api/stats/daily?days=7"); } catch (e) { /* 忽略 */ }
    },

    async loadStaffUsers() {
      if (!this.isStaff) return;
      try { this.staffUsers = await this.api("/api/auth/users"); } catch (e) { /* 忽略 */ }
    },

    resetFilters() {
      this.filters = { status: "", category: "", priority: "", q: "", mine: false, page: 1, pageSize: this.filters.pageSize };
      this.loadTickets(1);
    },

    async loadTickets(page) {
      if (typeof page === "number") this.filters.page = page;
      this.loadingTickets = true;
      const p = new URLSearchParams({ page: this.filters.page, page_size: this.filters.pageSize });
      ["status", "category", "priority", "q"].forEach((k) => { if (this.filters[k]) p.set(k, this.filters[k]); });
      if (this.filters.mine) p.set("mine", "true");
      try {
        const data = await this.api("/api/tickets?" + p.toString());
        this.tickets = data.items; this.total = data.total;
      } catch (e) { /* 忽略 */ } finally { this.loadingTickets = false; }
    },

    async openTicket(id) {
      this.suggestion = null; this.replyText = "";
      try {
        this.current = await this.api("/api/tickets/" + id);
        this.assigneeTo = this.current.assignee_id;
        this.drawer = true;
      } catch (e) { /* 忽略 */ }
    },

    async refreshCurrent() {
      if (!this.current) return;
      this.current = await this.api("/api/tickets/" + this.current.id);
      this.loadTickets(this.filters.page);
      if (this.isStaff) this.loadOverview();
    },

    async claim() {
      await this.api("/api/tickets/" + this.current.id, { method: "PATCH", body: JSON.stringify({ assignee_id: this.user.id }) });
      this.$message.success("已认领");
      this.current.assignee_id = this.user.id;
      await this.refreshCurrent();
    },

    async assignTo(uid) {
      if (!uid) return;
      await this.api("/api/tickets/" + this.current.id, { method: "PATCH", body: JSON.stringify({ assignee_id: uid }) });
      this.$message.success("已分派");
      await this.refreshCurrent();
    },

    async changeStatus(status) {
      try {
        await this.$confirm(`确认把工单 #${this.current.id} 状态改为「${STATUS[status]}」？`, "状态流转", { type: "warning" });
      } catch (e) { return; }
      await this.api("/api/tickets/" + this.current.id, { method: "PATCH", body: JSON.stringify({ status }) });
      this.$message.success("状态已更新");
      await this.refreshCurrent();
    },

    async runSuggest() {
      this.suggestLoading = true;
      try {
        const data = await this.api("/api/tickets/" + this.current.id + "/suggest", { method: "POST" });
        this.suggestion = data;
        this.replyText = data.draft.refuse ? "" : data.draft.content;
      } catch (e) { /* 忽略 */ } finally { this.suggestLoading = false; }
    },

    async adoptDraft() {
      const d = this.suggestion.draft;
      await this.api("/api/tickets/" + this.current.id + "/messages", {
        method: "POST",
        body: JSON.stringify({ content: d.content, is_ai_draft: true, citations: d.citations || [] }),
      });
      this.$message.success("已采纳 AI 建议并发送");
      this.suggestion = null; this.replyText = "";
      await this.refreshCurrent();
    },

    async sendReply() {
      if (!this.replyText.trim()) return this.$message.warning("回复内容不能为空");
      await this.api("/api/tickets/" + this.current.id + "/messages", {
        method: "POST", body: JSON.stringify({ content: this.replyText, is_ai_draft: false, citations: [] }),
      });
      this.replyText = "";
      this.$message.success("已发送");
      await this.refreshCurrent();
    },

    async submitCreate() {
      if (!this.createForm.title.trim()) return this.$message.warning("请输入标题");
      this.creating = true;
      try {
        const body = { title: this.createForm.title, content: this.createForm.content, order_no: this.createForm.order_no, amount: this.createForm.amount };
        const data = await this.api("/api/tickets", { method: "POST", body: JSON.stringify(body) });
        const t = data.ticket;
        this.$message.success(`已受理，AI 判定：${CATEGORY[t.category]} / 优先级${PRIORITY[t.priority]}`);
        this.createVisible = false;
        this.createForm = { title: "", content: "", order_no: "", amount: null };
        this.loadTickets(1);
        this.openTicket(t.id);
      } catch (e) { /* 忽略 */ } finally { this.creating = false; }
    },

    async submitFeedback() {
      await this.api("/api/tickets/" + this.current.id + "/feedback", {
        method: "POST", body: JSON.stringify({ rating: this.rating, comment: this.rateComment }),
      });
      this.rateVisible = false;
      this.$message.success("感谢评价");
    },

    async doKbSearch() {
      if (!this.kbQuery.trim()) return this.$message.warning("请输入问题");
      try {
        const data = await this.api("/api/kb/search?q=" + encodeURIComponent(this.kbQuery) + "&k=5");
        this.kbHits = data.hits;
      } catch (e) { /* 忽略 */ }
    },

    async loadDocs() {
      try { this.docs = await this.api("/api/kb/docs"); } catch (e) { /* 忽略 */ }
    },
  },
  mounted() {
    this.loadHealth();
    if (this.token) this.afterLogin();
  },
});

vm.use(ElementPlus);
// 调试钩子：仅带 ?debug=1 时暴露根组件实例，便于自动化截图/演示
const qp = new URLSearchParams(location.search);
const instance = vm.mount("#app");
if (qp.get("debug")) window.__vm = instance;
if (qp.get("open")) setTimeout(() => window.__vm && window.__vm.openTicket(Number(qp.get("open"))), 1200);
if (qp.get("view")) setTimeout(() => window.__vm && window.__vm.switchView(qp.get("view")), 1600);
if (qp.get("suggest")) setTimeout(() => window.__vm && window.__vm.runSuggest(), 3600);
