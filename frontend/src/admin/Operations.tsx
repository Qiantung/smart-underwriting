import { useEffect, useState } from "react";
import {
  API_BASE_URL,
  apiRequest,
  getUploadedFilePreviewUrl,
} from "@/lib/http";
import type {
  CaseSnapshot,
  CaseSummaryItem,
  Product,
  ProductRuleBindingItem,
} from "@/types/contract";

const field = "rounded-md border border-slate-300 bg-white px-3 py-2 text-sm";
const action =
  "rounded-md bg-emerald-800 px-4 py-2 text-sm text-white disabled:opacity-50";
type Items<T> = { items: T[]; total: number };

const reviewLabels: Record<string, string> = {
  AUTO_APPROVED: "自动通过",
  PENDING_REVIEW: "待人工复核",
  CONFIRMED: "已确认",
  OVERRIDDEN: "已改判",
};
const bindingLabels: Record<string, string> = {
  CATEGORY_DEFAULT: "险种默认",
  OVERRIDE_INCLUDE: "单独增绑",
  OVERRIDE_EXCLUDE: "单独解绑",
};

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
    try {
      setError("");
      setNotice("");
      await apiRequest(
        `/api/v1/products/${encodeURIComponent(selected.product_code)}/rule-overrides`,
        {
          method: "PUT",
          body: JSON.stringify({
            operator_name: operator,
            overrides: [{ rule_code: ruleCode, action: mode, reason }],
          }),
        },
      );
      setNotice("产品规则配置已更新");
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
          <p role="alert" className="text-red-700">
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
              ["age_range_label", "投保年龄"],
              ["occupation_range_label", "职业范围"],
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
            产品上架
          </label>
        </div>
        <div className="flex gap-3">
          <button className={action} onClick={() => void saveProduct()}>
            保存产品
          </button>
          <button
            className="text-sm text-slate-600"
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
        <p role="alert" className="rounded bg-red-50 p-3 text-red-800">
          {error}
        </p>
      )}
      {notice && (
        <p className="rounded bg-emerald-50 p-3 text-emerald-800">{notice}</p>
      )}
      {!selected && (
        <button
          className={action}
          onClick={() => {
            setSelected(null);
            setProductDraft({
              product_code: "",
              product_name: "",
              product_category: "寿险",
              coverage_summary: "",
              age_range_label: "",
              occupation_range_label: "",
              is_active: true,
            });
            setEditing(true);
          }}
        >
          新建产品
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
                void loadBindings(p);
              }}
              className="rounded-xl border bg-white p-6 text-left hover:border-emerald-600"
            >
              <span className="text-xs text-emerald-700">
                {p.product_category} · {p.product_code}
              </span>
              <h2 className="mt-2 font-semibold">{p.product_name}</h2>
              <p className="mt-2 text-sm text-slate-500">
                {p.coverage_summary}
              </p>
              <p className="mt-4 text-sm">
                已关联 {p.bound_rules_count ?? 0} 条规则 →
              </p>
            </button>
          ))}
        </div>
      ) : (
        <div className="space-y-4 rounded-xl border bg-white p-6">
          <button
            className="text-sm text-emerald-700"
            onClick={() => setSelected(null)}
          >
            ← 返回产品列表
          </button>
          <h2 className="text-lg font-semibold">
            {selected.product_name} · 规则配置
          </h2>
          <div className="flex flex-wrap gap-2">
            <input
              className={field}
              placeholder="操作人"
              value={operator}
              onChange={(e) => setOperator(e.target.value)}
            />
            <input
              className={field}
              placeholder="调整原因"
              value={reason}
              onChange={(e) => setReason(e.target.value)}
            />
            <input
              className={field}
              placeholder="搜索已关联规则"
              value={keyword}
              onChange={(e) => setKeyword(e.target.value)}
            />
            <button
              className={action}
              onClick={() => void loadBindings(selected, keyword)}
            >
              查询
            </button>
          </div>
          <div className="flex gap-2">
            <input
              className={field}
              placeholder="输入规则编号跨险种增绑"
              value={code}
              onChange={(e) => setCode(e.target.value)}
            />
            <button
              className={action}
              onClick={() => void change(code.trim(), "INCLUDE")}
            >
              增绑
            </button>
          </div>
          <div className="max-h-[32rem] overflow-auto">
            <table className="w-full min-w-[700px] text-left text-sm">
              <thead>
                <tr className="border-b text-slate-500">
                  <th className="p-3">编号 / 名称</th>
                  <th>条件</th>
                  <th>来源 / 状态</th>
                  <th>配置</th>
                </tr>
              </thead>
              <tbody>
                {bindings.map((b) => (
                  <tr key={b.rule_code} className="border-b">
                    <td className="p-3">
                      {b.rule_code}
                      <br />
                      {b.rule_name}
                    </td>
                    <td>{b.condition_raw}</td>
                    <td>
                      {bindingLabels[b.binding_source] || b.binding_source}
                      <br />
                      {b.effective_enabled ? "生效" : "未生效"}
                    </td>
                    <td className="space-x-2 whitespace-nowrap">
                      <button
                        className="text-emerald-700"
                        onClick={() => void change(b.rule_code, "INCLUDE")}
                      >
                        增绑
                      </button>
                      <button
                        className="text-red-700"
                        onClick={() => void change(b.rule_code, "EXCLUDE")}
                      >
                        解绑
                      </button>
                      <button
                        className="text-slate-600"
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
  const [detail, setDetail] = useState<CaseSnapshot | null>(null);
  const [error, setError] = useState("");
  const [reviewer, setReviewer] = useState("");
  const [reason, setReason] = useState("");
  const [decision, setDecision] = useState("");
  const [rate, setRate] = useState("");
  const [months, setMonths] = useState("");
  const [exclusion, setExclusion] = useState("");
  const load = () => {
    const endpoint = pending ? "/api/v1/audit/pending-cases" : "/api/v1/cases";
    const query = new URLSearchParams({
      page: String(page),
      page_size: "10",
      ...(pending ? {} : { keyword: search }),
    });
    return apiRequest<Items<CaseSummaryItem>>(`${endpoint}?${query}`)
      .then((data) => {
        setItems(data.items);
        setTotal(data.total);
      })
      .catch((e: Error) => setError(e.message));
  };
  useEffect(() => {
    setDetail(null);
    setPage(1);
  }, [pending]);
  useEffect(() => {
    void load();
  }, [pending, page, search]);
  async function open(id: number) {
    try {
      setError("");
      setReviewer("");
      setReason("");
      setDecision("");
      setRate("");
      setMonths("");
      setExclusion("");
      setDetail(await apiRequest<CaseSnapshot>(`/api/v1/cases/${id}`));
    } catch (e) {
      setError(e instanceof Error ? e.message : "加载失败");
    }
  }
  async function review(mode: "CONFIRM" | "OVERRIDE") {
    if (!detail || !reviewer.trim() || !reason.trim()) {
      setError("请填写核保师姓名和复核理由");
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
            reviewer_name: reviewer,
            reason,
            override_conclusion: mode === "OVERRIDE" ? decision : null,
            override_extra_rate: rate === "" ? null : Number(rate),
            override_defer_months: months === "" ? null : Number(months),
            override_exclusion_part: exclusion || null,
          }),
        },
      );
      setDetail(result);
      await load();
    } catch (e) {
      setError(e instanceof Error ? e.message : "提交失败");
    }
  }
  return (
    <div className="space-y-4">
      {error && (
        <p role="alert" className="rounded bg-red-50 p-3 text-red-800">
          {error}
        </p>
      )}
      {!detail ? (
        <div className="rounded-xl border bg-white p-6">
          {!pending && (
            <div className="flex gap-2">
              <input
                className={field}
                value={keyword}
                onChange={(e) => setKeyword(e.target.value)}
                placeholder="案件号、客户或规则编号"
              />
              <button
                className={action}
                onClick={() => {
                  setPage(1);
                  setSearch(keyword);
                }}
              >
                查询
              </button>
            </div>
          )}
          <p className="my-4 text-sm text-slate-500">共 {total} 条记录</p>
          <div className="overflow-x-auto">
            <table className="w-full min-w-[720px] text-left text-sm">
              <thead>
                <tr className="border-b">
                  <th className="p-3">案件</th>
                  <th>客户</th>
                  <th>产品</th>
                  <th>结论</th>
                  <th>复核状态</th>
                  <th>时间</th>
                </tr>
              </thead>
              <tbody>
                {items.map((c) => (
                  <tr className="border-b" key={c.case_id}>
                    <td className="p-3">
                      <button
                        className="text-emerald-700"
                        onClick={() => void open(c.case_id)}
                      >
                        #{c.case_id}
                      </button>
                    </td>
                    <td>{c.customer_name_masked}</td>
                    <td>{c.product_name}</td>
                    <td>{c.conclusion}</td>
                    <td>{reviewLabels[c.review_status] || c.review_status}</td>
                    <td>{c.created_at}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          <div className="mt-4 flex gap-4 text-sm">
            <button disabled={page <= 1} onClick={() => setPage(page - 1)}>
              上一页
            </button>
            第 {page} 页
            <button
              disabled={page * 10 >= total}
              onClick={() => setPage(page + 1)}
            >
              下一页
            </button>
          </div>
        </div>
      ) : (
        <div className="space-y-5 rounded-xl border bg-white p-6">
          <button className="text-emerald-700" onClick={() => setDetail(null)}>
            ← 返回列表
          </button>
          <h2 className="text-lg font-semibold">
            案件 #{detail.case_id} · {detail.customer_name_masked}
          </h2>
          <p>
            {detail.product_name}　初始结论：{detail.initial_conclusion}
            　当前结论：{detail.conclusion}
          </p>
          <p className="text-sm">
            复核状态：
            {reviewLabels[detail.review_status] || detail.review_status}　工单：
            {detail.work_order_no || "—"}
          </p>
          <div>
            <h3 className="font-semibold">命中规则</h3>
            {detail.hit_rules.map((r) => (
              <p className="mt-2 text-sm" key={r.rule_code}>
                {r.rule_code} {r.rule_name} · {r.conclusion} ·{" "}
                {r.hit_elements_text}
              </p>
            ))}
          </div>
          <div>
            <h3 className="font-semibold">附件与报告</h3>
            {detail.uploaded_files?.map((f) => (
              <a
                className="mr-4 text-sm text-emerald-700"
                target="_blank"
                rel="noreferrer"
                href={getUploadedFilePreviewUrl(f.file_id)}
                key={f.file_id}
              >
                {f.file_name}
              </a>
            ))}
            <a
              className="mr-4 text-sm text-emerald-700"
              target="_blank"
              rel="noreferrer"
              href={`${API_BASE_URL}/api/v1/reports/cases/${detail.case_id}/standard.pdf?format=html`}
            >
              预览核保报告
            </a>
            <a
              className="text-sm text-emerald-700"
              href={`${API_BASE_URL}/api/v1/reports/cases/${detail.case_id}/standard.pdf?download=true`}
            >
              下载 PDF
            </a>
          </div>
          <div>
            <h3 className="font-semibold">审计记录</h3>
            {detail.audit_timeline?.length ? (
              detail.audit_timeline.map((log) => (
                <p className="mt-2 text-sm" key={log.id}>
                  {log.created_at} · {log.actor_name} · {log.action} ·{" "}
                  {log.reason}
                </p>
              ))
            ) : (
              <p className="text-sm text-slate-500">暂无记录</p>
            )}
          </div>
          {detail.review_status === "PENDING_REVIEW" && (
            <div className="space-y-3 rounded-lg bg-slate-50 p-4">
              <h3 className="font-semibold">人工复核</h3>
              <div className="flex flex-wrap gap-2">
                <input
                  className={field}
                  placeholder="核保师姓名"
                  value={reviewer}
                  onChange={(e) => setReviewer(e.target.value)}
                />
                <input
                  className={field}
                  placeholder="复核理由"
                  value={reason}
                  onChange={(e) => setReason(e.target.value)}
                />
                <select
                  className={field}
                  value={decision}
                  onChange={(e) => setDecision(e.target.value)}
                >
                  <option value="">请选择改判结论</option>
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
                  placeholder="加费比例"
                  type="number"
                  value={rate}
                  onChange={(e) => setRate(e.target.value)}
                />
                <input
                  className={field}
                  placeholder="延期月数"
                  type="number"
                  value={months}
                  onChange={(e) => setMonths(e.target.value)}
                />
                <input
                  className={field}
                  placeholder="除外部位"
                  value={exclusion}
                  onChange={(e) => setExclusion(e.target.value)}
                />
              </div>
              <div className="flex gap-2">
                <button
                  className={action}
                  onClick={() => void review("CONFIRM")}
                >
                  确认初审
                </button>
                <button
                  className={action}
                  onClick={() => void review("OVERRIDE")}
                >
                  提交改判
                </button>
              </div>
            </div>
          )}
          <p className="text-xs text-slate-500">{detail.disclaimer}</p>
        </div>
      )}
    </div>
  );
}
