import { useEffect, useState } from "react";
import {
  API_BASE_URL,
  apiRequest,
  getUploadedFilePreviewUrl,
} from "@/lib/http";
import type {
  AuditLogItem,
  CaseSnapshot,
  CaseSummaryItem,
  Product,
  ProductRuleBindingItem,
} from "@/types/contract";

const field = "rounded-md border border-slate-300 bg-white px-3 py-2 text-sm";
const action =
  "rounded-md bg-emerald-800 px-4 py-2 text-sm font-medium text-white hover:bg-emerald-700 disabled:opacity-50";
const secondaryBtn =
  "rounded-md border border-slate-300 bg-white px-3 py-2 text-sm text-slate-700 hover:bg-slate-50 disabled:opacity-50";
type Items<T> = { items: T[]; total?: number };

const reviewLabels: Record<string, string> = {
  AUTO_APPROVED: "自动通过",
  PENDING_REVIEW: "待人工复核",
  CONFIRMED: "已确认初审",
  OVERRIDDEN: "人工已改判",
};

const stageLabels: Record<string, string> = {
  STAGE_1_ELIGIBILITY: "第一阶段：投保规则前置拦截",
  STAGE_2_UNDERWRITING: "第二阶段：核保规则两层裁决",
  MANUAL_OVERRIDE: "人工核保师复核改判",
};

const bindingLabels: Record<string, string> = {
  CATEGORY_DEFAULT: "险种默认",
  OVERRIDE_INCLUDE: "单独增绑",
  OVERRIDE_EXCLUDE: "单独解绑",
};

const actionLabels: Record<string, string> = {
  RULE_CREATE: "新建规则",
  RULE_UPDATE: "修改规则",
  RULE_DELETE: "删除规则",
  RULE_IMPORT: "Excel批量导入规则",
  PRODUCT_CREATE: "新建产品",
  PRODUCT_UPDATE: "编辑产品",
  PRODUCT_RULE_BINDING_UPDATE: "产品规则绑定调整",
  AUTO_EVALUATE: "引擎自动核保",
  CONFIRM_INITIAL: "人工确认初审",
  MANUAL_OVERRIDE: "人工复核改判",
};

function conclusionBadgeClass(conclusion: string): string {
  if (conclusion.includes("拒保") || conclusion.includes("延期")) {
    return "bg-red-100 text-red-800 border-red-200";
  }
  if (conclusion.includes("加费") || conclusion.includes("除外")) {
    return "bg-amber-100 text-amber-800 border-amber-200";
  }
  return "bg-emerald-100 text-emerald-800 border-emerald-200";
}

function reviewBadgeClass(status: string): string {
  if (status === "PENDING_REVIEW") return "bg-amber-100 text-amber-800";
  if (status === "OVERRIDDEN") return "bg-purple-100 text-purple-800";
  if (status === "CONFIRMED") return "bg-blue-100 text-blue-800";
  return "bg-slate-100 text-slate-700";
}

function trafficBadgeClass(level: string): string {
  if (level === "RED") return "bg-red-100 text-red-800";
  if (level === "YELLOW") return "bg-amber-100 text-amber-800";
  return "bg-emerald-100 text-emerald-800";
}

export function Products() {
  const [products, setProducts] = useState<Product[]>([]);
  const [selected, setSelected] = useState<Product | null>(null);
  const [bindings, setBindings] = useState<ProductRuleBindingItem[]>([]);
  const [keyword, setKeyword] = useState("");
  const [code, setCode] = useState("");
  const [reason, setReason] = useState("");
  const [operator, setOperator] = useState("");
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const [editing, setEditing] = useState(false);
  const [productDraft, setProductDraft] = useState<Product | null>(null);

  const load = () =>
    apiRequest<Items<Product>>("/api/v1/products")
      .then((v) => setProducts(v.items))
      .catch((e: Error) => setError(e.message));

  const loadBindings = (product: Product, search = "") =>
    apiRequest<Items<ProductRuleBindingItem>>(
      `/api/v1/products/${encodeURIComponent(product.product_code)}/rules?${new URLSearchParams({ keyword: search })}`,
    )
      .then((v) => setBindings(v.items))
      .catch((e: Error) => setError(e.message));

  useEffect(() => {
    void load();
  }, []);

  async function change(
    ruleCode: string,
    mode: "INCLUDE" | "EXCLUDE" | "DEFAULT",
  ) {
    if (!selected || !operator.trim() || !reason.trim()) {
      setError("请填写操作人及调整原因");
      return;
    }
    if (!ruleCode) {
      setError("请输入有效的规则编号（如 UW-CC-015）");
      return;
    }
    try {
      setError("");
      setNotice("");
      await apiRequest(
        `/api/v1/products/${encodeURIComponent(selected.product_code)}/rule-overrides`,
        {
          method: "PUT",
          body: JSON.stringify({
            operator_name: operator.trim(),
            overrides: [{ rule_code: ruleCode, action: mode, reason: reason.trim() }],
          }),
        },
      );
      setNotice(`产品规则配置已更新（${ruleCode} → ${mode}）`);
      if (mode === "INCLUDE" && code.trim() === ruleCode) {
        setCode("");
      }
      await loadBindings(selected, keyword);
      await load();
    } catch (e) {
      setError(e instanceof Error ? e.message : "操作失败");
    }
  }

  async function saveProduct() {
    if (!productDraft) return;
    try {
      setError("");
      await apiRequest(
        selected
          ? `/api/v1/products/${encodeURIComponent(selected.product_code)}`
          : "/api/v1/products",
        {
          method: selected ? "PUT" : "POST",
          body: JSON.stringify(productDraft),
        },
      );
      setEditing(false);
      setSelected(null);
      setNotice("产品信息已保存");
      await load();
    } catch (e) {
      setError(e instanceof Error ? e.message : "保存失败");
    }
  }

  if (editing && productDraft)
    return (
      <div className="space-y-4 rounded-xl border bg-white p-6">
        {error && (
          <p role="alert" className="text-sm text-red-700">
            {error}
          </p>
        )}
        <h2 className="text-lg font-semibold">
          {selected ? "编辑产品" : "新建产品"}
        </h2>
        <div className="grid gap-4 sm:grid-cols-2">
          {(
            [
              ["product_code", "产品编号"],
              ["product_name", "产品名称"],
              ["coverage_summary", "保障简介"],
              ["max_sum_assured_text", "保额说明"],
              ["age_range_label", "投保年龄范围"],
              ["occupation_range_label", "职业类别范围"],
            ] as const
          ).map(([key, label]) => (
            <label key={key} className="text-sm">
              {label}
              <input
                disabled={key === "product_code" && !!selected}
                className={`${field} mt-1 w-full`}
                value={productDraft[key] || ""}
                onChange={(e) =>
                  setProductDraft({ ...productDraft, [key]: e.target.value })
                }
              />
            </label>
          ))}
          <label className="text-sm">
            险种
            <select
              className={`${field} mt-1 w-full`}
              value={productDraft.product_category}
              onChange={(e) =>
                setProductDraft({
                  ...productDraft,
                  product_category: e.target
                    .value as Product["product_category"],
                })
              }
            >
              {["寿险", "健康险", "重疾险", "意外险"].map((v) => (
                <option key={v}>{v}</option>
              ))}
            </select>
          </label>
          <label className="flex items-center gap-2 text-sm">
            <input
              type="checkbox"
              checked={productDraft.is_active}
              onChange={(e) =>
                setProductDraft({
                  ...productDraft,
                  is_active: e.target.checked,
                })
              }
            />
            产品上架（C端可见并允许投保预核保）
          </label>
        </div>
        <div className="flex gap-3">
          <button className={action} onClick={() => void saveProduct()}>
            保存产品
          </button>
          <button
            className={secondaryBtn}
            onClick={() => setEditing(false)}
          >
            取消
          </button>
        </div>
      </div>
    );

  return (
    <div className="space-y-5">
      {error && (
        <p role="alert" className="rounded bg-red-50 p-3 text-sm text-red-800">
          {error}
        </p>
      )}
      {notice && (
        <p className="rounded bg-emerald-50 p-3 text-sm text-emerald-800">{notice}</p>
      )}
      {!selected && (
        <button
          className={action}
          onClick={() => {
            setSelected(null);
            setError("");
            setNotice("");
            setProductDraft({
              product_code: "",
              product_name: "",
              product_category: "寿险",
              coverage_summary: "",
              max_sum_assured_text: "",
              age_range_label: "0-60周岁",
              occupation_range_label: "1-4类",
              is_active: true,
            });
            setEditing(true);
          }}
        >
          ＋ 新建产品
        </button>
      )}
      {selected && (
        <button
          className={action}
          onClick={() => {
            setProductDraft({ ...selected });
            setEditing(true);
          }}
        >
          编辑产品信息
        </button>
      )}
      {!selected ? (
        <div className="grid gap-4 lg:grid-cols-2">
          {products.map((p) => (
            <button
              key={p.product_code}
              onClick={() => {
                setSelected(p);
                setKeyword("");
                setCode("");
                setError("");
                setNotice("");
                void loadBindings(p, "");
              }}
              className="rounded-xl border bg-white p-6 text-left transition hover:border-emerald-600 hover:shadow-sm"
            >
              <div className="flex items-center justify-between gap-2">
                <span className="text-xs font-medium text-emerald-700">
                  {p.product_category} · {p.product_code}
                </span>
                <span
                  className={`rounded-full px-2.5 py-0.5 text-xs font-medium ${
                    p.is_active
                      ? "bg-emerald-100 text-emerald-800"
                      : "bg-slate-200 text-slate-600"
                  }`}
                >
                  {p.is_active ? "已上架" : "已下架"}
                </span>
              </div>
              <h2 className="mt-2 text-base font-semibold text-slate-900">
                {p.product_name}
              </h2>
              <p className="mt-2 text-sm text-slate-500">
                {p.coverage_summary}
              </p>
              <div className="mt-3 flex flex-wrap gap-x-4 gap-y-1 text-xs text-slate-600">
                <span>投保年龄：{p.age_range_label}</span>
                <span>职业范围：{p.occupation_range_label}</span>
                {p.max_sum_assured_text && (
                  <span>最高保额：{p.max_sum_assured_text}</span>
                )}
              </div>
              <p className="mt-4 text-sm font-medium text-emerald-800">
                当前生效关联 {p.bound_rules_count ?? 0} 条规则 →
              </p>
            </button>
          ))}
        </div>
      ) : (
        <div className="space-y-4 rounded-xl border bg-white p-6">
          <button
            className="text-sm text-emerald-700 hover:underline"
            onClick={() => {
              setSelected(null);
              setError("");
              setNotice("");
            }}
          >
            ← 返回产品列表
          </button>
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div>
              <h2 className="text-lg font-semibold">
                {selected.product_name}（{selected.product_code}）· 适用规则集配置
              </h2>
              <p className="mt-1 text-xs text-slate-500">
                默认险种：{selected.product_category} ｜ 投保年龄：{selected.age_range_label} ｜ 职业范围：{selected.occupation_range_label}
              </p>
            </div>
            <span
              className={`rounded-full px-3 py-1 text-xs font-medium ${
                selected.is_active
                  ? "bg-emerald-100 text-emerald-800"
                  : "bg-slate-200 text-slate-600"
              }`}
            >
              {selected.is_active ? "已上架" : "已下架"}
            </span>
          </div>
          <div className="flex flex-wrap gap-2">
            <input
              className={field}
              placeholder="操作人（必填，如 张规则设置员）"
              value={operator}
              onChange={(e) => setOperator(e.target.value)}
            />
            <input
              className={`${field} min-w-[14rem]`}
              placeholder="调整原因（必填，写入监管审计日志）"
              value={reason}
              onChange={(e) => setReason(e.target.value)}
            />
            <input
              className={field}
              placeholder="搜索已关联规则编号/名称/条件"
              value={keyword}
              onChange={(e) => setKeyword(e.target.value)}
              onKeyDown={(e) => {
                if (e.key === "Enter") void loadBindings(selected, keyword);
              }}
            />
            <button
              className={action}
              onClick={() => void loadBindings(selected, keyword)}
            >
              查询
            </button>
          </div>
          <div className="flex flex-wrap items-center gap-2">
            <input
              className={field}
              placeholder="输入规则编号跨险种增绑（如 UW-CC-015）"
              value={code}
              onChange={(e) => setCode(e.target.value)}
            />
            <button
              className={action}
              onClick={() => void change(code.trim(), "INCLUDE")}
            >
              跨险种增绑
            </button>
          </div>
          <div className="max-h-[32rem] overflow-auto">
            <table className="w-full min-w-[780px] text-left text-sm">
              <thead>
                <tr className="border-b text-slate-500">
                  <th className="p-3">编号 / 名称</th>
                  <th>类型 / 优先级 / 结论</th>
                  <th>触发条件</th>
                  <th>来源 / 状态</th>
                  <th>配置操作</th>
                </tr>
              </thead>
              <tbody>
                {bindings.map((b) => (
                  <tr key={b.rule_code} className="border-b hover:bg-slate-50/60">
                    <td className="p-3">
                      <span className="font-mono text-xs font-semibold text-slate-900">
                        {b.rule_code}
                      </span>
                      <br />
                      <span>{b.rule_name}</span>
                    </td>
                    <td className="whitespace-nowrap pr-3 text-xs">
                      <span className="text-slate-600">{b.rule_type}</span> · P{b.priority}
                      <br />
                      <span
                        className={`mt-1 inline-block rounded border px-1.5 py-0.5 ${conclusionBadgeClass(
                          b.conclusion,
                        )}`}
                      >
                        {b.conclusion}
                      </span>
                    </td>
                    <td className="pr-3 text-xs text-slate-600">{b.condition_raw}</td>
                    <td className="whitespace-nowrap pr-3 text-xs">
                      <span>{bindingLabels[b.binding_source] || b.binding_source}</span>
                      <br />
                      <span
                        className={
                          b.effective_enabled
                            ? "font-medium text-emerald-700"
                            : "text-slate-400"
                        }
                      >
                        {b.effective_enabled ? "● 生效中" : "○ 未生效"}
                      </span>
                    </td>
                    <td className="space-x-2 whitespace-nowrap text-xs">
                      <button
                        className="font-medium text-emerald-700 hover:underline"
                        onClick={() => void change(b.rule_code, "INCLUDE")}
                      >
                        增绑
                      </button>
                      <button
                        className="font-medium text-red-700 hover:underline"
                        onClick={() => void change(b.rule_code, "EXCLUDE")}
                      >
                        解绑
                      </button>
                      <button
                        className="text-slate-600 hover:underline"
                        onClick={() => void change(b.rule_code, "DEFAULT")}
                      >
                        恢复默认
                      </button>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
      )}
    </div>
  );
}

export function Cases({ pending }: { pending: boolean }) {
  const [items, setItems] = useState<CaseSummaryItem[]>([]);
  const [total, setTotal] = useState(0);
  const [page, setPage] = useState(1);
  const [keyword, setKeyword] = useState("");
  const [search, setSearch] = useState("");
  const [categoryFilter, setCategoryFilter] = useState("");
  const [conclusionFilter, setConclusionFilter] = useState("");
  const [reviewStatusFilter, setReviewStatusFilter] = useState("");
  const [detail, setDetail] = useState<CaseSnapshot | null>(null);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const [reviewer, setReviewer] = useState("");
  const [reason, setReason] = useState("");
  const [decision, setDecision] = useState("");
  const [rate, setRate] = useState("");
  const [months, setMonths] = useState("");
  const [exclusion, setExclusion] = useState("");
  const [showReReview, setShowReReview] = useState(false);

  const load = () => {
    const endpoint = pending ? "/api/v1/audit/pending-cases" : "/api/v1/cases";
    const query = new URLSearchParams({
      page: String(page),
      page_size: "10",
    });
    if (!pending) {
      if (search.trim()) query.set("keyword", search.trim());
      if (categoryFilter) query.set("product_category", categoryFilter);
      if (conclusionFilter) query.set("conclusion", conclusionFilter);
      if (reviewStatusFilter) query.set("review_status", reviewStatusFilter);
    }
    return apiRequest<Items<CaseSummaryItem>>(`${endpoint}?${query}`)
      .then((data) => {
        setItems(data.items);
        setTotal(data.total ?? data.items.length);
      })
      .catch((e: Error) => setError(e.message));
  };

  useEffect(() => {
    setDetail(null);
    setPage(1);
    setError("");
    setNotice("");
  }, [pending]);

  useEffect(() => {
    void load();
  }, [pending, page, search, categoryFilter, conclusionFilter, reviewStatusFilter]);

  async function open(id: number) {
    try {
      setError("");
      setNotice("");
      setReviewer("");
      setReason("");
      setDecision("");
      setRate("");
      setMonths("");
      setExclusion("");
      setShowReReview(false);
      setDetail(await apiRequest<CaseSnapshot>(`/api/v1/cases/${id}`));
    } catch (e) {
      setError(e instanceof Error ? e.message : "加载失败");
    }
  }

  async function review(mode: "CONFIRM" | "OVERRIDE") {
    if (!detail || !reviewer.trim() || !reason.trim()) {
      setError("请填写核保师姓名和复核理由（满足监管合规留痕要求）");
      return;
    }
    if (mode === "OVERRIDE" && !decision) {
      setError("请选择改判结论");
      return;
    }
    if (
      mode === "OVERRIDE" &&
      ((decision.includes("加费") &&
        (rate === "" || !Number.isFinite(Number(rate)) || Number(rate) < 0)) ||
        (decision.includes("除外") && !exclusion.trim()) ||
        (decision === "延期承保" &&
          (months === "" ||
            !Number.isInteger(Number(months)) ||
            Number(months) <= 0)))
    ) {
      setError("改判时请填写有效的加费比例、除外部位或延期月数");
      return;
    }
    try {
      setError("");
      const result = await apiRequest<CaseSnapshot>(
        `/api/v1/audit/cases/${detail.case_id}/review`,
        {
          method: "POST",
          body: JSON.stringify({
            action: mode,
            reviewer_name: reviewer.trim(),
            reason: reason.trim(),
            override_conclusion: mode === "OVERRIDE" ? decision : null,
            override_extra_rate: rate === "" ? null : Number(rate),
            override_defer_months: months === "" ? null : Number(months),
            override_exclusion_part: exclusion.trim() || null,
          }),
        },
      );
      setDetail(result);
      setShowReReview(false);
      setNotice(
        mode === "CONFIRM"
          ? "已确认初审结论，监管审计日志已落库。"
          : `人工改判已生效（新结论：${result.conclusion}），监管审计日志已落库。`,
      );
      await load();
    } catch (e) {
      setError(e instanceof Error ? e.message : "提交失败");
    }
  }

  return (
    <div className="space-y-4">
      {error && (
        <p role="alert" className="rounded bg-red-50 p-3 text-sm text-red-800">
          {error}
        </p>
      )}
      {notice && (
        <p role="status" className="rounded bg-emerald-50 p-3 text-sm text-emerald-800">
          {notice}
        </p>
      )}
      {!detail ? (
        <div className="rounded-xl border bg-white p-6">
          {!pending && (
            <div className="flex flex-wrap items-center gap-2">
              <input
                className={`${field} min-w-[15rem]`}
                value={keyword}
                onChange={(e) => setKeyword(e.target.value)}
                onKeyDown={(e) => {
                  if (e.key === "Enter") {
                    setPage(1);
                    setSearch(keyword);
                  }
                }}
                placeholder="案件号、会话ID、客户、手机号、工单号或规则编号"
              />
              <select
                aria-label="险种筛选"
                className={field}
                value={categoryFilter}
                onChange={(e) => {
                  setPage(1);
                  setCategoryFilter(e.target.value);
                }}
              >
                <option value="">全部险种</option>
                {["寿险", "健康险", "重疾险", "意外险"].map((c) => (
                  <option key={c} value={c}>
                    {c}
                  </option>
                ))}
              </select>
              <select
                aria-label="核保结论筛选"
                className={field}
                value={conclusionFilter}
                onChange={(e) => {
                  setPage(1);
                  setConclusionFilter(e.target.value);
                }}
              >
                <option value="">全部结论</option>
                {[
                  "标准体承保",
                  "加费承保",
                  "除外责任",
                  "加费承保+除外责任",
                  "延期承保",
                  "拒保",
                ].map((c) => (
                  <option key={c} value={c}>
                    {c}
                  </option>
                ))}
              </select>
              <select
                aria-label="复核状态筛选"
                className={field}
                value={reviewStatusFilter}
                onChange={(e) => {
                  setPage(1);
                  setReviewStatusFilter(e.target.value);
                }}
              >
                <option value="">全部复核状态</option>
                <option value="PENDING_REVIEW">待人工复核</option>
                <option value="AUTO_APPROVED">自动通过</option>
                <option value="CONFIRMED">已确认初审</option>
                <option value="OVERRIDDEN">人工已改判</option>
              </select>
              <button
                className={action}
                onClick={() => {
                  setPage(1);
                  setSearch(keyword);
                }}
              >
                查询
              </button>
              {(search || categoryFilter || conclusionFilter || reviewStatusFilter) && (
                <button
                  className={secondaryBtn}
                  onClick={() => {
                    setKeyword("");
                    setSearch("");
                    setCategoryFilter("");
                    setConclusionFilter("");
                    setReviewStatusFilter("");
                    setPage(1);
                  }}
                >
                  重置
                </button>
              )}
            </div>
          )}
          <p className="my-4 text-sm text-slate-500">
            {pending ? `当前待人工复核工单共 ${total} 笔` : `共检索到 ${total} 笔历史核保案件`}
          </p>
          <div className="overflow-x-auto">
            <table className="w-full min-w-[820px] text-left text-sm">
              <thead>
                <tr className="border-b text-slate-500">
                  <th className="p-3">案件 / 工单</th>
                  <th>客户 / 电话</th>
                  <th>咨询产品</th>
                  <th>核保结论</th>
                  <th>命中规则</th>
                  <th>复核状态</th>
                  <th>时间</th>
                  <th>操作</th>
                </tr>
              </thead>
              <tbody>
                {items.length === 0 ? (
                  <tr>
                    <td colSpan={8} className="p-6 text-center text-slate-400">
                      暂无符合条件的核保案件记录
                    </td>
                  </tr>
                ) : (
                  items.map((c) => (
                    <tr className="border-b hover:bg-slate-50/70" key={c.case_id}>
                      <td className="p-3">
                        <button
                          className="font-semibold text-emerald-700 hover:underline"
                          onClick={() => void open(c.case_id)}
                        >
                          #{c.case_id}
                        </button>
                        {c.work_order_no && c.work_order_no !== "-" && (
                          <div className="text-xs text-slate-500">{c.work_order_no}</div>
                        )}
                      </td>
                      <td>
                        <div>{c.customer_name_masked}</div>
                        <div className="text-xs text-slate-500">{c.customer_phone_masked}</div>
                      </td>
                      <td>
                        <div>{c.product_name}</div>
                        <div className="text-xs text-slate-500">
                          {c.product_category} · {c.product_code}
                        </div>
                      </td>
                      <td>
                        <span
                          className={`inline-block rounded border px-2 py-0.5 text-xs font-medium ${conclusionBadgeClass(
                            c.conclusion,
                          )}`}
                        >
                          {c.conclusion}
                        </span>
                      </td>
                      <td className="max-w-[11rem] truncate font-mono text-xs text-slate-600">
                        {c.hit_rule_codes_str || "-"}
                      </td>
                      <td>
                        <span
                          className={`inline-block rounded-full px-2.5 py-0.5 text-xs font-medium ${reviewBadgeClass(
                            c.review_status,
                          )}`}
                        >
                          {reviewLabels[c.review_status] || c.review_status}
                        </span>
                      </td>
                      <td className="whitespace-nowrap text-xs text-slate-500">
                        {c.created_at}
                      </td>
                      <td>
                        <button
                          className="text-xs font-medium text-emerald-700 hover:underline"
                          onClick={() => void open(c.case_id)}
                        >
                          {c.review_status === "PENDING_REVIEW" ? "进入复核" : "查看详情"}
                        </button>
                      </td>
                    </tr>
                  ))
                )}
              </tbody>
            </table>
          </div>
          <div className="mt-4 flex items-center gap-4 text-sm">
            <button
              className={secondaryBtn}
              disabled={page <= 1}
              onClick={() => setPage(page - 1)}
            >
              上一页
            </button>
            <span>第 {page} 页</span>
            <button
              className={secondaryBtn}
              disabled={page * 10 >= total}
              onClick={() => setPage(page + 1)}
            >
              下一页
            </button>
          </div>
        </div>
      ) : (
        <div className="space-y-5 rounded-xl border bg-white p-6">
          <div className="flex flex-wrap items-center justify-between gap-3">
            <button
              className="text-sm text-emerald-700 hover:underline"
              onClick={() => {
                setDetail(null);
                setNotice("");
                setError("");
              }}
            >
              ← 返回案件列表
            </button>
            <div className="flex flex-wrap items-center gap-2">
              {detail.uploaded_files?.map((f) => (
                <a
                  className={secondaryBtn}
                  target="_blank"
                  rel="noreferrer"
                  href={getUploadedFilePreviewUrl(f.file_id)}
                  key={f.file_id}
                >
                  查看上传原件：{f.file_name}
                </a>
              ))}
              <a
                className={secondaryBtn}
                target="_blank"
                rel="noreferrer"
                href={`${API_BASE_URL}/api/v1/reports/cases/${detail.case_id}/standard.pdf?format=html`}
              >
                在线预览标准报告
              </a>
              <a
                className={action}
                href={`${API_BASE_URL}/api/v1/reports/cases/${detail.case_id}/standard.pdf?download=true`}
              >
                下载标准 PDF 报告
              </a>
            </div>
          </div>

          <div className="flex flex-wrap items-center justify-between gap-3 border-b pb-4">
            <div>
              <h2 className="text-xl font-semibold text-slate-900">
                结论编号 #{detail.case_id} · {detail.customer_name_masked}（{detail.customer_phone_masked}）
              </h2>
              <p className="mt-1 text-xs text-slate-500">
                会话ID：{detail.session_id ?? "-"} ｜ 任务ID：{detail.task_id} ｜ 工单号：{detail.work_order_no || "-"} ｜ 创建时间：{detail.created_at}
              </p>
            </div>
            <div className="flex items-center gap-2">
              <span
                className={`rounded border px-3 py-1 text-sm font-semibold ${conclusionBadgeClass(
                  detail.conclusion,
                )}`}
              >
                当前结论：{detail.conclusion}
              </span>
              <span
                className={`rounded-full px-3 py-1 text-xs font-medium ${reviewBadgeClass(
                  detail.review_status,
                )}`}
              >
                {reviewLabels[detail.review_status] || detail.review_status}
              </span>
            </div>
          </div>

          {/* 结构化核保详情核心网格 */}
          <div className="grid gap-3 rounded-lg border bg-slate-50/70 p-4 text-sm sm:grid-cols-2 lg:grid-cols-4">
            <div>
              <span className="text-xs text-slate-500">咨询产品</span>
              <p className="mt-0.5 font-medium">
                {detail.product_name}（{detail.product_code}）
              </p>
            </div>
            <div>
              <span className="text-xs text-slate-500">裁决阶段</span>
              <p className="mt-0.5 font-medium">
                {stageLabels[detail.decision_stage] || detail.decision_stage}
              </p>
            </div>
            <div>
              <span className="text-xs text-slate-500">初审结论 → 最终结论</span>
              <p className="mt-0.5 font-medium">
                {detail.initial_conclusion} → {detail.conclusion}
              </p>
            </div>
            <div>
              <span className="text-xs text-slate-500">是否转人工复核</span>
              <p className="mt-0.5 font-medium">
                {detail.need_manual_review ? "是" : "否"}
              </p>
            </div>
            <div>
              <span className="text-xs text-slate-500">加费信息</span>
              <p className="mt-0.5 font-medium">{detail.extra_fee_display || "-"}</p>
            </div>
            <div>
              <span className="text-xs text-slate-500">除外部位 / 责任</span>
              <p className="mt-0.5 font-medium">{detail.exclusion_part || "-"}</p>
            </div>
            <div>
              <span className="text-xs text-slate-500">延期月数</span>
              <p className="mt-0.5 font-medium">{detail.defer_display || "-"}</p>
            </div>
            <div>
              <span className="text-xs text-slate-500">生效规则编号</span>
              <p className="mt-0.5 font-mono text-xs font-medium">
                {detail.hit_rule_codes_str || "-"}
              </p>
            </div>
            <div className="sm:col-span-2 lg:col-span-4">
              <span className="text-xs text-slate-500">结构化核保要素快照</span>
              <p className="mt-1 rounded border bg-white p-2.5 text-slate-800">
                {detail.elements_display_text || "-"}
              </p>
            </div>
          </div>

          {/* 转人工原因与未覆盖阳性异常警示 */}
          {(Boolean(detail.manual_review_reasons?.length) ||
            Boolean(detail.uncovered_findings?.length)) && (
            <div className="rounded-lg border border-amber-200 bg-amber-50 p-4 text-sm text-amber-950">
              <h3 className="font-semibold">转人工复核触发原因与风险提示</h3>
              {detail.manual_review_reasons?.map((r, idx) => (
                <p key={idx} className="mt-1">
                  • {r}
                </p>
              ))}
              {Boolean(detail.uncovered_findings?.length) && (
                <p className="mt-1.5 font-medium">
                  当前险种规则库未覆盖阳性异常：{detail.uncovered_findings?.join("、")}
                </p>
              )}
            </div>
          )}

          {/* 对话问答摘要 */}
          <div>
            <h3 className="font-semibold">AI 对话采集问答摘要</h3>
            <p className="mt-2 whitespace-pre-line rounded-lg border bg-slate-50/50 p-3 text-sm text-slate-700">
              {detail.dialogue_summary || "本次评估由结构化表单直接测算，暂无多轮对话摘要。"}
            </p>
          </div>

          {/* 红黄绿风险提示 */}
          {Boolean(detail.risk_highlights?.length) && (
            <div>
              <h3 className="font-semibold">核心风险点分级标注</h3>
              <div className="mt-2 grid gap-2 sm:grid-cols-2">
                {detail.risk_highlights?.map((item, idx) => (
                  <div
                    key={idx}
                    className="flex items-start gap-2 rounded-lg border p-3 text-sm"
                  >
                    <span
                      className={`shrink-0 rounded px-2 py-0.5 text-xs font-semibold ${trafficBadgeClass(
                        item.level,
                      )}`}
                    >
                      {item.level === "RED"
                        ? "红灯"
                        : item.level === "YELLOW"
                          ? "黄灯"
                          : "绿灯"}
                    </span>
                    <div>
                      <p className="font-medium text-slate-900">{item.label}</p>
                      <p className="text-xs text-slate-600">{item.detail}</p>
                    </div>
                  </div>
                ))}
              </div>
            </div>
          )}

          {/* 命中规则与同维度被覆盖规则证据 */}
          <div>
            <h3 className="font-semibold">
              生效命中规则推理路径（{detail.hit_rules.length} 条）
            </h3>
            {detail.hit_rules.length ? (
              <div className="mt-2 overflow-x-auto">
                <table className="w-full min-w-[680px] border text-left text-xs">
                  <thead className="bg-slate-50 text-slate-600">
                    <tr>
                      <th className="border p-2">规则ID</th>
                      <th className="border p-2">规则名称</th>
                      <th className="border p-2">维度 / 优先级</th>
                      <th className="border p-2">结论</th>
                      <th className="border p-2">命中要素与触发阈值</th>
                    </tr>
                  </thead>
                  <tbody>
                    {detail.hit_rules.map((r) => (
                      <tr key={r.rule_code}>
                        <td className="border p-2 font-mono font-semibold">
                          {r.rule_code}
                        </td>
                        <td className="border p-2">{r.rule_name}</td>
                        <td className="border p-2">
                          {r.risk_group} · P{r.priority}
                        </td>
                        <td className="border p-2">{r.conclusion}</td>
                        <td className="border p-2">{r.hit_elements_text}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            ) : (
              <p className="mt-2 text-sm text-slate-500">
                未命中任何非标或拦截规则（按标准体承保）。
              </p>
            )}
            {Boolean(detail.overridden_rules?.length) && (
              <details className="mt-2 text-xs text-slate-600">
                <summary className="cursor-pointer font-medium text-emerald-800">
                  查看同风险维度被高优先级规则覆盖的候选规则（{detail.overridden_rules?.length} 条）
                </summary>
                <ul className="mt-2 space-y-1 rounded border bg-slate-50 p-3">
                  {detail.overridden_rules?.map((ov) => (
                    <li key={ov.rule_code}>
                      {ov.rule_code}（{ov.rule_name}，P{ov.priority}，{ov.conclusion}）→ 被同组更高优规则{" "}
                      <strong>{ov.overridden_by_rule_code}</strong> 覆盖
                    </li>
                  ))}
                </ul>
              </details>
            )}
          </div>

          {/* 同病多险种横向对比快照 */}
          {Boolean(detail.multi_product_matrix?.length) && (
            <div>
              <h3 className="font-semibold">同病多险种横向对比矩阵</h3>
              <div className="mt-2 grid gap-3 sm:grid-cols-2 xl:grid-cols-4">
                {detail.multi_product_matrix?.map((m) => (
                  <div key={m.product_code} className="rounded-lg border p-3 text-xs">
                    <div className="flex items-center justify-between">
                      <span className="font-semibold text-slate-700">
                        {m.product_category}
                      </span>
                      <span
                        className={`rounded px-2 py-0.5 font-medium ${trafficBadgeClass(
                          m.traffic_light,
                        )}`}
                      >
                        {m.conclusion}
                      </span>
                    </div>
                    <p className="mt-1 text-slate-800">{m.product_name}</p>
                    <p className="mt-1 text-slate-500">{m.summary_tip}</p>
                  </div>
                ))}
              </div>
            </div>
          )}

          {/* 已复核记录回显 */}
          {detail.reviewed_by && (
            <div className="rounded-lg border border-blue-200 bg-blue-50/60 p-4 text-sm">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <h3 className="font-semibold text-blue-950">最近一次人工复核结论留痕</h3>
                {!showReReview && detail.review_status !== "PENDING_REVIEW" && (
                  <button
                    className="text-xs font-medium text-emerald-800 hover:underline"
                    onClick={() => setShowReReview(true)}
                  >
                    重新人工改判
                  </button>
                )}
              </div>
              <p className="mt-1 text-slate-700">
                复核核保师：<strong>{detail.reviewed_by}</strong> ｜ 复核时间：{detail.reviewed_at || "-"}
              </p>
              <p className="mt-1 text-slate-700">
                专业复核意见：{detail.review_comment || "-"}
              </p>
            </div>
          )}

          {/* 人工复核操作工作台 */}
          {(detail.review_status === "PENDING_REVIEW" || showReReview) && (
            <div className="space-y-3 rounded-lg border border-emerald-200 bg-emerald-50/40 p-4">
              <h3 className="font-semibold text-emerald-950">
                人工核保师复核与改判工作台
              </h3>
              <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-3">
                <input
                  className={field}
                  placeholder="核保师姓名（必填，如 王资深核保师）"
                  value={reviewer}
                  onChange={(e) => setReviewer(e.target.value)}
                />
                <input
                  className={`${field} sm:col-span-2`}
                  placeholder="专业复核 / 改判理由（必填，生成带电子时间戳监管审计日志）"
                  value={reason}
                  onChange={(e) => setReason(e.target.value)}
                />
                <select
                  className={field}
                  value={decision}
                  onChange={(e) => setDecision(e.target.value)}
                >
                  <option value="">改判时选择新核保结论</option>
                  {[
                    "标准体承保",
                    "加费承保",
                    "除外责任",
                    "加费承保+除外责任",
                    "延期承保",
                    "拒保",
                  ].map((v) => (
                    <option key={v}>{v}</option>
                  ))}
                </select>
                <input
                  className={field}
                  placeholder="加费比例（%，加费时填）"
                  type="number"
                  value={rate}
                  onChange={(e) => setRate(e.target.value)}
                />
                <input
                  className={field}
                  placeholder="延期月数（月，延期时填）"
                  type="number"
                  value={months}
                  onChange={(e) => setMonths(e.target.value)}
                />
                <input
                  className={`${field} sm:col-span-2 lg:col-span-3`}
                  placeholder="除外部位/疾病描述（除外责任时填，如：甲状腺癌及其转移责任除外）"
                  value={exclusion}
                  onChange={(e) => setExclusion(e.target.value)}
                />
              </div>
              <div className="flex flex-wrap gap-2">
                <button
                  className={action}
                  onClick={() => void review("CONFIRM")}
                >
                  确认维持初审结论
                </button>
                <button
                  className="rounded-md bg-amber-700 px-4 py-2 text-sm font-medium text-white hover:bg-amber-600"
                  onClick={() => void review("OVERRIDE")}
                >
                  提交人工改判
                </button>
                {showReReview && (
                  <button
                    className={secondaryBtn}
                    onClick={() => setShowReReview(false)}
                  >
                    取消
                  </button>
                )}
              </div>
            </div>
          )}

          {/* 案件审计时间轴 */}
          <div>
            <h3 className="font-semibold">本案监管审计留痕时间轴</h3>
            {detail.audit_timeline?.length ? (
              <div className="mt-2 space-y-2">
                {detail.audit_timeline.map((log) => (
                  <div
                    className="rounded border bg-slate-50/70 p-3 text-xs text-slate-700"
                    key={log.id}
                  >
                    <div className="flex flex-wrap justify-between gap-2 font-medium text-slate-900">
                      <span>
                        {actionLabels[log.action] || log.action} · {log.actor_name}（{log.actor_role}）
                      </span>
                      <span className="text-slate-500">{log.created_at}</span>
                    </div>
                    <p className="mt-1">{log.reason}</p>
                  </div>
                ))}
              </div>
            ) : (
              <p className="mt-2 text-sm text-slate-500">暂无记录</p>
            )}
          </div>

          <p className="border-t pt-3 text-xs text-slate-500">{detail.disclaimer}</p>
        </div>
      )}
    </div>
  );
}

export function AuditLogs() {
  const [logs, setLogs] = useState<AuditLogItem[]>([]);
  const [entityType, setEntityType] = useState("");
  const [entityId, setEntityId] = useState("");
  const [searchId, setSearchId] = useState("");
  const [error, setError] = useState("");

  const loadLogs = () => {
    const query = new URLSearchParams({ limit: "80" });
    if (entityType) query.set("entity_type", entityType);
    if (searchId.trim()) query.set("entity_id", searchId.trim());
    return apiRequest<Items<AuditLogItem>>(`/api/v1/audit/logs?${query}`)
      .then((res) => {
        setError("");
        setLogs(res.items);
      })
      .catch((e: Error) => setError(e.message));
  };

  useEffect(() => {
    void loadLogs();
  }, [entityType, searchId]);

  return (
    <div className="space-y-4 rounded-xl border bg-white p-6">
      {error && (
        <p role="alert" className="rounded bg-red-50 p-3 text-sm text-red-800">
          {error}
        </p>
      )}
      <div className="flex flex-wrap items-center gap-2">
        <select
          aria-label="审计实体类型"
          className={field}
          value={entityType}
          onChange={(e) => setEntityType(e.target.value)}
        >
          <option value="">全部审计对象</option>
          <option value="RULE">规则库变更 (RULE)</option>
          <option value="PRODUCT">产品与规则绑定 (PRODUCT)</option>
          <option value="CASE">案件裁决与人工复核 (CASE)</option>
        </select>
        <input
          className={`${field} min-w-[16rem]`}
          placeholder="按编号精确过滤（如 UW-CC-023、ACC-001 或案件ID）"
          value={entityId}
          onChange={(e) => setEntityId(e.target.value)}
          onKeyDown={(e) => {
            if (e.key === "Enter") setSearchId(entityId);
          }}
        />
        <button className={action} onClick={() => setSearchId(entityId)}>
          筛选日志
        </button>
        {(entityType || searchId) && (
          <button
            className={secondaryBtn}
            onClick={() => {
              setEntityType("");
              setEntityId("");
              setSearchId("");
            }}
          >
            重置
          </button>
        )}
      </div>

      <p className="text-xs text-slate-500">
        共展示最近 {logs.length} 条不可篡改监管审计记录（对齐金融监管总局人工智能应用可解释与留痕规范）。
      </p>

      <div className="space-y-3">
        {logs.length === 0 ? (
          <p className="py-8 text-center text-sm text-slate-400">
            暂无匹配的监管审计日志记录
          </p>
        ) : (
          logs.map((log) => (
            <div key={log.id} className="rounded-lg border p-4 text-sm">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <div className="flex flex-wrap items-center gap-2">
                  <span className="rounded bg-emerald-100 px-2 py-0.5 font-mono text-xs font-semibold text-emerald-900">
                    {log.entity_type} · {log.entity_id}
                  </span>
                  <span className="font-semibold text-slate-900">
                    {actionLabels[log.action] || log.action}
                  </span>
                  <span className="text-xs text-slate-500">
                    操作人：{log.actor_name}（{log.actor_role}）
                  </span>
                </div>
                <span className="text-xs text-slate-500">{log.created_at}</span>
              </div>
              <p className="mt-2 text-slate-700">{log.reason}</p>
              {(log.before_snapshot || log.after_snapshot) && (
                <details className="mt-2 text-xs">
                  <summary className="cursor-pointer font-medium text-emerald-700">
                    查看变更前后结构化快照对比
                  </summary>
                  <div className="mt-2 grid gap-3 lg:grid-cols-2">
                    {log.before_snapshot && (
                      <div>
                        <p className="mb-1 font-medium text-slate-500">变更前快照 (Before)</p>
                        <pre className="max-h-56 overflow-auto rounded bg-slate-900 p-3 text-slate-100">
                          {JSON.stringify(log.before_snapshot, null, 2)}
                        </pre>
                      </div>
                    )}
                    {log.after_snapshot && (
                      <div>
                        <p className="mb-1 font-medium text-slate-500">变更后快照 (After)</p>
                        <pre className="max-h-56 overflow-auto rounded bg-slate-900 p-3 text-slate-100">
                          {JSON.stringify(log.after_snapshot, null, 2)}
                        </pre>
                      </div>
                    )}
                  </div>
                </details>
              )}
            </div>
          ))
        )}
      </div>
    </div>
  );
}
