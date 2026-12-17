import { useEffect, useRef, useState } from "react";
import { Link } from "react-router-dom";
import { API_BASE_URL, apiRequest } from "@/lib/http";
import type {
  ConditionNode,
  ConditionOperator,
  RuleFieldDictionaryResponse,
  RuleItem,
  DashboardStatsResponse,
} from "@/types/contract";
import { Cases, Products } from "./Operations";
import { DashboardCharts } from "./Charts";

type Page<T> = { items: T[]; total: number };
type ImportResult = { imported_count: number; warning_count: number };
const categories = ["寿险", "健康险", "重疾险", "意外险"];
const conclusions = [
  "标准体承保",
  "加费承保",
  "除外责任",
  "延期承保",
  "拒保",
] as const;
const inputClass =
  "rounded-md border border-slate-300 bg-white px-3 py-2 text-sm";
const buttonClass =
  "rounded-md bg-emerald-800 px-4 py-2 text-sm font-medium text-white hover:bg-emerald-700 disabled:opacity-50";

function referencedFields(node: ConditionNode): string[] {
  if (node.type === "atom") return [node.field];
  return [...new Set(node.children.flatMap(referencedFields))];
}

function SelfTestFields({
  node,
  dictionary,
  values,
  onChange,
}: {
  node: ConditionNode;
  dictionary: RuleFieldDictionaryResponse;
  values: Record<string, string>;
  onChange: (values: Record<string, string>) => void;
}) {
  const fieldKeys = referencedFields(node);
  if (!fieldKeys.length) {
    return <p className="text-sm text-slate-500">请先添加规则条件。</p>;
  }
  return (
    <div className="grid gap-4 sm:grid-cols-2">
      {fieldKeys.map((key) => {
        const field = dictionary.fields.find((item) => item.field_key === key);
        if (!field) return null;
        const value = values[key] ?? "";
        const options =
          field.enum_options ||
          (field.value_type === "bool"
            ? [
                { label: "是", value: true },
                { label: "否", value: false },
              ]
            : []);
        return (
          <label className="text-sm text-slate-700" key={key}>
            {field.field_cn}
            {field.unit ? `（${field.unit}）` : ""}
            {options.length ? (
              <select
                className={`${inputClass} mt-1 w-full`}
                value={value}
                onChange={(event) =>
                  onChange({ ...values, [key]: event.target.value })
                }
              >
                <option value="">未填写</option>
                {options.map((option) => (
                  <option
                    key={String(option.value)}
                    value={String(option.value)}
                  >
                    {option.label}
                  </option>
                ))}
              </select>
            ) : (
              <input
                className={`${inputClass} mt-1 w-full`}
                type={
                  field.value_type === "int" || field.value_type === "float"
                    ? "number"
                    : "text"
                }
                value={value}
                placeholder={
                  field.value_type === "disease_list"
                    ? "多个疾病用逗号分隔"
                    : "未填写"
                }
                onChange={(event) =>
                  onChange({ ...values, [key]: event.target.value })
                }
              />
            )}
          </label>
        );
      })}
    </div>
  );
}

function ResultViewer({ value }: { value: string }) {
  const data = JSON.parse(value) as {
    matched?: boolean;
    hit_elements_text?: string;
    total_scanned_cases?: number;
    affected_cases_count?: number;
    summary_text?: string;
    transition_counts?: Array<{
      from_conclusion: string;
      to_conclusion: string;
      count: number;
    }>;
    affected_cases?: Array<{
      case_id: number;
      customer_name_masked: string;
      product_name: string;
      before_conclusion: string;
      after_conclusion: string;
    }>;
  };
  if (typeof data.matched === "boolean")
    return (
      <div role="status" className="rounded-lg bg-emerald-50 p-4 text-sm">
        <p className="font-semibold">
          自测结果：{data.matched ? "条件命中" : "条件未命中"}
        </p>
        <p className="mt-2">命中要素：{data.hit_elements_text || "无"}</p>
      </div>
    );
  return (
    <div
      role="status"
      className="space-y-3 rounded-lg bg-emerald-50 p-4 text-sm"
    >
      <p className="font-semibold">影响面回测</p>
      <p>
        扫描 {data.total_scanned_cases ?? 0} 个历史案件，
        {data.affected_cases_count ?? 0} 个案件的结论发生变化。
      </p>
      {data.summary_text && <p>{data.summary_text}</p>}
      {data.transition_counts?.map((item, index) => (
        <p key={index}>
          {item.from_conclusion} → {item.to_conclusion}：{item.count} 件
        </p>
      ))}
      {data.affected_cases?.map((item) => (
        <p key={item.case_id}>
          案件 #{item.case_id} · {item.customer_name_masked} ·{" "}
          {item.product_name}：{item.before_conclusion} →{" "}
          {item.after_conclusion}
        </p>
      ))}
    </div>
  );
}

function ConditionEditor({
  node,
  fields,
  onChange,
  onDelete,
}: {
  node: ConditionNode;
  fields: RuleFieldDictionaryResponse;
  onChange: (node: ConditionNode) => void;
  onDelete?: () => void;
}) {
  if (node.type === "atom") {
    const field = fields.fields.find((item) => item.field_key === node.field);
    return (
      <div className="flex flex-wrap items-center gap-2 rounded-lg border bg-white p-3">
        <select
          className={inputClass}
          value={node.field}
          onChange={(event) => {
            const next = fields.fields.find(
              (item) => item.field_key === event.target.value,
            );
            onChange({
              ...node,
              field: event.target.value,
              op: next?.allowed_ops[0] || "eq",
              value:
                next?.value_type === "bool"
                  ? true
                  : next?.value_type === "int" || next?.value_type === "float"
                    ? 0
                    : "",
            });
          }}
        >
          {fields.fields.map((item) => (
            <option key={item.field_key} value={item.field_key}>
              {item.field_cn}
            </option>
          ))}
        </select>
        <select
          className={inputClass}
          value={node.op}
          onChange={(event) =>
            onChange({ ...node, op: event.target.value as ConditionOperator })
          }
        >
          {(field?.allowed_ops || [node.op]).map((op) => (
            <option key={op} value={op}>
              {fields.operators.find((item) => item.op === op)?.label_cn || op}
            </option>
          ))}
        </select>
        {field?.value_type === "bool" ? (
          <select
            className={inputClass}
            value={String(node.value)}
            onChange={(event) =>
              onChange({ ...node, value: event.target.value === "true" })
            }
          >
            <option value="true">是</option>
            <option value="false">否</option>
          </select>
        ) : field?.enum_options?.length ? (
          <select
            className={inputClass}
            value={String(node.value)}
            onChange={(event) => {
              const option = field.enum_options?.find(
                (item) => String(item.value) === event.target.value,
              );
              if (option) onChange({ ...node, value: option.value });
            }}
          >
            <option value="">请选择</option>
            {field.enum_options.map((option) => (
              <option key={String(option.value)} value={String(option.value)}>
                {option.label}
              </option>
            ))}
          </select>
        ) : (
          <input
            className={inputClass}
            aria-label="条件值"
            type={
              field?.value_type === "int" || field?.value_type === "float"
                ? "number"
                : "text"
            }
            value={String(node.value)}
            onChange={(event) =>
              onChange({
                ...node,
                value:
                  event.target.type === "number" && event.target.value !== ""
                    ? Number(event.target.value)
                    : event.target.value,
              })
            }
          />
        )}
        <span className="text-sm text-slate-500">{field?.unit}</span>
        {onDelete && (
          <button className="text-sm text-red-700" onClick={onDelete}>
            删除条件
          </button>
        )}
      </div>
    );
  }
  return (
    <div className="space-y-3 rounded-lg border border-emerald-200 bg-emerald-50/50 p-4">
      <div className="flex items-center gap-3">
        <span className="text-sm font-medium">条件组</span>
        <select
          className={inputClass}
          value={node.logic}
          onChange={(e) =>
            onChange({ ...node, logic: e.target.value as "AND" | "OR" })
          }
        >
          <option value="AND">全部满足</option>
          <option value="OR">满足任一</option>
        </select>
        {onDelete && (
          <button className="text-sm text-red-700" onClick={onDelete}>
            删除组
          </button>
        )}
      </div>
      {node.children.map((child, index) => (
        <ConditionEditor
          key={index}
          node={child}
          fields={fields}
          onChange={(updated) =>
            onChange({
              ...node,
              children: node.children.map((item, i) =>
                i === index ? updated : item,
              ),
            })
          }
          onDelete={() =>
            onChange({
              ...node,
              children: node.children.filter((_, i) => i !== index),
            })
          }
        />
      ))}
      <div className="flex gap-3 text-sm text-emerald-800">
        <button
          onClick={() => {
            const first = fields.fields[0];
            if (first)
              onChange({
                ...node,
                children: [
                  ...node.children,
                  {
                    type: "atom",
                    field: first.field_key,
                    op: first.allowed_ops[0] || "eq",
                    value:
                      first.value_type === "bool"
                        ? true
                        : first.value_type === "int" ||
                            first.value_type === "float"
                          ? 0
                          : "",
                  },
                ],
              });
          }}
        >
          ＋ 添加条件
        </button>
        <button
          onClick={() =>
            onChange({
              ...node,
              children: [
                ...node.children,
                { type: "group", logic: "AND", children: [] },
              ],
            })
          }
        >
          ＋ 添加条件组
        </button>
      </div>
    </div>
  );
}

function CreateRule({
  fields,
  onCreated,
}: {
  fields: RuleFieldDictionaryResponse | null;
  onCreated: () => void;
}) {
  const [open, setOpen] = useState(false);
  const [name, setName] = useState("");
  const [category, setCategory] = useState("寿险");
  const [type, setType] = useState("核保规则");
  const [risk, setRisk] = useState("");
  const [priority, setPriority] = useState(10);
  const [conclusion, setConclusion] = useState("标准体承保");
  const [tree, setTree] = useState<ConditionNode>({
    type: "group",
    logic: "AND",
    children: [],
  });
  const [operator, setOperator] = useState("");
  const [reason, setReason] = useState("");
  const [error, setError] = useState("");
  const [rate, setRate] = useState("");
  const [months, setMonths] = useState("");
  const [exclusion, setExclusion] = useState("");
  async function save() {
    if (!name.trim() || !operator.trim() || !reason.trim()) {
      setError("请填写规则名称、操作人和修改原因");
      return;
    }
    try {
      await apiRequest("/api/v1/rules", {
        method: "POST",
        body: JSON.stringify({
          rule_name: name,
          product_category: category,
          rule_type: type,
          risk_group: risk,
          priority,
          conclusion,
          condition_ast: tree,
          operator_name: operator,
          change_reason: reason,
          extra_rate: rate === "" ? null : Number(rate),
          defer_months: months === "" ? null : Number(months),
          exclusion_part: exclusion || null,
        }),
      });
      setOpen(false);
      setName("");
      setTree({ type: "group", logic: "AND", children: [] });
      setError("");
      onCreated();
    } catch (e) {
      setError(e instanceof Error ? e.message : "新建失败");
    }
  }
  if (!open)
    return (
      <button className={`${buttonClass} mb-4`} onClick={() => setOpen(true)}>
        新建规则
      </button>
    );
  return (
    <div className="mb-5 space-y-4 rounded-xl border bg-white p-6">
      <h2 className="font-semibold">新建规则</h2>
      {error && (
        <p role="alert" className="text-sm text-red-700">
          {error}
        </p>
      )}
      <div className="grid gap-3 sm:grid-cols-2 xl:grid-cols-3">
        <input
          className={inputClass}
          placeholder="规则名称"
          value={name}
          onChange={(e) => setName(e.target.value)}
        />
        <select
          className={inputClass}
          value={category}
          onChange={(e) => setCategory(e.target.value)}
        >
          {categories.map((v) => (
            <option key={v}>{v}</option>
          ))}
        </select>
        <select
          className={inputClass}
          value={type}
          onChange={(e) => setType(e.target.value)}
        >
          <option>核保规则</option>
          <option>投保规则</option>
        </select>
        <input
          className={inputClass}
          placeholder="风险维度"
          value={risk}
          onChange={(e) => setRisk(e.target.value)}
        />
        <input
          className={inputClass}
          aria-label="优先级"
          type="number"
          value={priority}
          onChange={(e) => setPriority(Number(e.target.value))}
        />
        <select
          className={inputClass}
          value={conclusion}
          onChange={(e) => setConclusion(e.target.value)}
        >
          {conclusions.map((v) => (
            <option key={v}>{v}</option>
          ))}
        </select>
        <input
          className={inputClass}
          type="number"
          placeholder="加费比例"
          value={rate}
          onChange={(e) => setRate(e.target.value)}
        />
        <input
          className={inputClass}
          type="number"
          placeholder="延期月数"
          value={months}
          onChange={(e) => setMonths(e.target.value)}
        />
        <input
          className={inputClass}
          placeholder="除外部位"
          value={exclusion}
          onChange={(e) => setExclusion(e.target.value)}
        />
        <input
          className={inputClass}
          placeholder="操作人"
          value={operator}
          onChange={(e) => setOperator(e.target.value)}
        />
        <input
          className={inputClass}
          placeholder="修改原因"
          value={reason}
          onChange={(e) => setReason(e.target.value)}
        />
      </div>
      {fields ? (
        <ConditionEditor node={tree} fields={fields} onChange={setTree} />
      ) : (
        <p>字段字典尚未加载</p>
      )}
      <div className="flex gap-4">
        <button className={buttonClass} onClick={() => void save()}>
          保存新规则
        </button>
        <button className="text-sm" onClick={() => setOpen(false)}>
          取消
        </button>
      </div>
    </div>
  );
}

export function AdminApp() {
  const [section, setSection] = useState<
    "dashboard" | "rules" | "products" | "cases" | "review"
  >("dashboard");
  const [stats, setStats] = useState<DashboardStatsResponse | null>(null);
  const [rules, setRules] = useState<Page<RuleItem>>({ items: [], total: 0 });
  const [fields, setFields] = useState<RuleFieldDictionaryResponse | null>(
    null,
  );
  const [keyword, setKeyword] = useState("");
  const [search, setSearch] = useState("");
  const [category, setCategory] = useState("");
  const [ruleType, setRuleType] = useState("");
  const [conclusionFilter, setConclusionFilter] = useState("");
  const [published, setPublished] = useState("");
  const [page, setPage] = useState(1);
  const [draft, setDraft] = useState<RuleItem | null>(null);
  const [error, setError] = useState("");
  const [message, setMessage] = useState("");
  const [profile, setProfile] = useState<Record<string, string>>({});
  const [result, setResult] = useState("");
  const impactDialog = useRef<HTMLDialogElement>(null);
  const [impact, setImpact] = useState("");
  useEffect(() => {
    setImpact("");
    setResult("");
  }, [draft]);
  const [reason, setReason] = useState("");
  const [operator, setOperator] = useState("");
  const [busy, setBusy] = useState(false);
  const [importFile, setImportFile] = useState<File | null>(null);
  const loadRules = () => {
    const params = new URLSearchParams({
      keyword: search,
      product_category: category,
      rule_type: ruleType,
      conclusion: conclusionFilter,
      page: String(page),
      page_size: "10",
    });
    if (published) params.set("is_published", published);
    return apiRequest<Page<RuleItem>>(`/api/v1/rules?${params}`)
      .then(setRules)
      .catch((e: Error) => setError(e.message));
  };
  useEffect(() => {
    if (section !== "dashboard") return;
    let active = true;
    apiRequest<DashboardStatsResponse>("/api/v1/stats/dashboard")
      .then((data) => { if (active) setStats(data); })
      .catch((e: Error) => { if (active) setError(e.message); });
    return () => { active = false; };
  }, [section]);
  useEffect(() => {
    apiRequest<RuleFieldDictionaryResponse>("/api/v1/meta/fields")
      .then(setFields)
      .catch((e: Error) => setError(e.message));
  }, []);
  useEffect(() => {
    if (section === "rules") void loadRules();
  }, [section, search, category, ruleType, conclusionFilter, published, page]);
  async function act(task: () => Promise<void>) {
    setBusy(true);
    setError("");
    setMessage("");
    try {
      await task();
    } catch (e) {
      setError(e instanceof Error ? e.message : "操作失败");
    } finally {
      setBusy(false);
    }
  }
  const payload = () => ({
    ...draft,
    operator_name: operator,
    change_reason: reason,
  });
  const titles = {
    dashboard: "经营概览",
    rules: "规则管理",
    products: "产品规则配置",
    cases: "核保案件",
    review: "人工复核",
  };
  return (
    <div className="min-h-screen bg-slate-50 text-slate-800">
      <div className="flex min-h-screen">
        <aside className="w-36 shrink-0 bg-emerald-950 px-3 py-7 text-white sm:w-44 lg:w-60 lg:px-5">
          <p className="text-lg font-semibold">瑞泰人寿</p>
          <p className="mt-1 text-xs text-emerald-200">
            智能预核保 · 核保师后台
          </p>
          <nav className="mt-10 space-y-2">
            {(
              [
                ["dashboard", "经营概览"],
                ["rules", "规则管理"],
                ["products", "产品规则配置"],
                ["cases", "核保案件"],
                ["review", "人工复核"],
              ] as const
            ).map(([key, label]) => (
              <button
                key={key}
                className={`block w-full rounded-md px-3 py-3 text-left text-sm ${section === key ? "bg-emerald-800 font-medium" : "text-emerald-100 hover:bg-emerald-900"}`}
                onClick={() => {
                  setSection(key);
                  setMessage("");
                  setDraft(null);
                  setError("");
                }}
              >
                {label}
              </button>
            ))}
          </nav>
          <Link className="mt-12 block px-4 text-sm text-emerald-200" to="/">
            返回系统入口
          </Link>
        </aside>
        <main className="min-w-0 flex-1 p-4 lg:p-8">
          <header className="mb-8">
            <p className="text-sm text-emerald-700">核保工作台</p>
            <h1 className="mt-1 text-2xl font-semibold">{titles[section]}</h1>
          </header>
          {error && (
            <div
              role="alert"
              className="mb-4 rounded-lg bg-red-50 p-4 text-sm text-red-800"
            >
              {error}
            </div>
          )}
          {message && (
            <div
              role="status"
              className="mb-4 rounded-lg bg-emerald-50 p-4 text-sm text-emerald-800"
            >
              {message}
            </div>
          )}
          {section === "products" && <Products />}
          {section === "cases" && <Cases pending={false} />}
          {section === "review" && <Cases pending />}
          {section === "rules" && !draft && (
            <CreateRule
              fields={fields}
              onCreated={() => {
                setMessage("规则已创建");
                void loadRules();
              }}
            />
          )}
          {section === "rules" && !draft && (
            <div className="mb-4 flex flex-wrap gap-3">
              <select
                aria-label="规则类型"
                className={inputClass}
                value={ruleType}
                onChange={(event) => {
                  setPage(1);
                  setRuleType(event.target.value);
                }}
              >
                <option value="">全部规则类型</option>
                <option>投保规则</option>
                <option>核保规则</option>
              </select>
              <select
                aria-label="核保结论"
                className={inputClass}
                value={conclusionFilter}
                onChange={(event) => {
                  setPage(1);
                  setConclusionFilter(event.target.value);
                }}
              >
                <option value="">全部结论</option>
                {conclusions.map((item) => (
                  <option key={item}>{item}</option>
                ))}
              </select>
              <select
                aria-label="规则状态"
                className={inputClass}
                value={published}
                onChange={(event) => {
                  setPage(1);
                  setPublished(event.target.value);
                }}
              >
                <option value="">全部状态</option>
                <option value="true">已发布</option>
                <option value="false">未发布</option>
              </select>
            </div>
          )}
          {section === "dashboard" &&
            (stats ? (
              <>
                <div className="grid grid-cols-2 gap-4 xl:grid-cols-4">
                  {[
                    ["核保案件", stats.kpis.total_cases],
                    ["规则总数", stats.kpis.total_rules],
                    [
                      "自动处理比例",
                      stats.kpis.total_cases
                        ? `${stats.kpis.auto_pass_rate}%`
                        : "—",
                    ],
                    ["待人工复核", stats.kpis.pending_review_count],
                  ].map(([label, value]) => (
                    <div key={label} className="rounded-xl border bg-white p-5">
                      <p className="text-sm text-slate-500">{label}</p>
                      <p className="mt-3 text-3xl font-semibold text-emerald-900">
                        {value}
                      </p>
                    </div>
                  ))}
                </div>
                <DashboardCharts stats={stats} />
                <div className="mt-6">
                  <div className="rounded-xl border bg-white p-6">
                    <h2 className="font-semibold">高频命中规则</h2>
                    {stats.top_hit_rules.length ? (
                      stats.top_hit_rules.map((item) => (
                        <div
                          key={item.rule_code}
                          className="mt-4 flex justify-between gap-4 text-sm"
                        >
                          <span>
                            {item.rule_code} {item.rule_name}
                          </span>
                          <span>{item.hit_count} 次</span>
                        </div>
                      ))
                    ) : (
                      <p className="mt-5 text-sm text-slate-500">
                        暂无规则命中记录
                      </p>
                    )}
                  </div>
                </div>
              </>
            ) : (
              <p className="text-sm text-slate-500">正在加载概览数据…</p>
            ))}
          {section === "rules" && !draft && (
            <div className="rounded-xl border bg-white p-6">
              <div className="flex flex-wrap items-center gap-3">
                <input
                  className={inputClass}
                  placeholder="规则编号、名称或条件"
                  value={keyword}
                  onChange={(e) => setKeyword(e.target.value)}
                  onKeyDown={(e) => {
                    if (e.key === "Enter") {
                      setPage(1);
                      setSearch(keyword);
                    }
                  }}
                />
                <select
                  className={inputClass}
                  value={category}
                  onChange={(e) => {
                    setPage(1);
                    setCategory(e.target.value);
                  }}
                >
                  <option value="">全部险种</option>
                  {categories.map((item) => (
                    <option key={item}>{item}</option>
                  ))}
                </select>
                <button
                  className={buttonClass}
                  onClick={() => {
                    setPage(1);
                    setSearch(keyword);
                  }}
                >
                  查询
                </button>
                <a
                  className="text-sm text-emerald-700"
                  href={`${API_BASE_URL}/api/v1/rules/export`}
                >
                  导出 Excel
                </a>
              </div>
              <div className="mt-5 flex items-center gap-3">
                <input
                  type="file"
                  accept=".xlsx"
                  className="text-sm"
                  onChange={(e) => setImportFile(e.target.files?.[0] || null)}
                />
                <button
                  disabled={!importFile || busy}
                  className={buttonClass}
                  onClick={() =>
                    void act(async () => {
                      if (!importFile) return;
                      const form = new FormData();
                      form.append("file", importFile);
                      form.append("mode", "append");
                      const data = await apiRequest<ImportResult>(
                        "/api/v1/rules/import",
                        { method: "POST", body: form },
                      );
                      setMessage(
                        `已导入 ${data.imported_count} 条规则，其中 ${data.warning_count} 条需要补充结论参数。`,
                      );
                      await loadRules();
                    })
                  }
                >
                  追加导入
                </button>
              </div>
              <p className="my-5 text-sm text-slate-500">
                共 {rules.total} 条规则
              </p>
              <div className="overflow-x-auto">
                <table className="w-full min-w-[700px] text-left text-sm">
                  <thead className="border-b text-slate-500">
                    <tr>
                      {[
                        "编号",
                        "规则名称",
                        "险种",
                        "优先级",
                        "结论",
                        "操作",
                      ].map((h) => (
                        <th className="px-2 py-3" key={h}>
                          {h}
                        </th>
                      ))}
                    </tr>
                  </thead>
                  <tbody>
                    {rules.items.map((rule) => (
                      <tr
                        className="border-b border-slate-100"
                        key={rule.rule_code}
                      >
                        <td className="px-2 py-4">{rule.rule_code}</td>
                        <td className="px-2 py-4">{rule.rule_name}</td>
                        <td className="px-2 py-4">{rule.product_category}</td>
                        <td className="px-2 py-4">{rule.priority}</td>
                        <td className="px-2 py-4">{rule.conclusion}</td>
                        <td className="px-2 py-4">
                          <button
                            className="text-emerald-700"
                            onClick={() => {
                              setDraft(structuredClone(rule));
                              setProfile({});
                              setResult("");
                              setReason("");
                              setOperator("");
                            }}
                          >
                            查看 / 编辑
                          </button>
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
              <div className="mt-5 flex items-center gap-4 text-sm">
                <button disabled={page <= 1} onClick={() => setPage(page - 1)}>
                  上一页
                </button>
                <span>第 {page} 页</span>
                <button
                  disabled={page * 10 >= rules.total}
                  onClick={() => setPage(page + 1)}
                >
                  下一页
                </button>
              </div>
            </div>
          )}
          {section === "rules" && draft && (
            <div className="space-y-5 rounded-xl border bg-white p-6">
              <div className="flex justify-between">
                <div>
                  <button
                    className="text-sm text-emerald-700"
                    onClick={() => setDraft(null)}
                  >
                    ← 返回规则库
                  </button>
                  <h2 className="mt-3 text-lg font-semibold">
                    {draft.rule_code} · {draft.rule_name}
                  </h2>
                  <p className="mt-1 text-sm text-slate-500">
                    原始条件：{draft.condition_raw}
                  </p>
                </div>
              </div>
              <div className="grid gap-4 text-sm sm:grid-cols-2 xl:grid-cols-3">
                <label>
                  规则名称
                  <input
                    className={`${inputClass} mt-1 w-full`}
                    value={draft.rule_name}
                    onChange={(e) =>
                      setDraft({ ...draft, rule_name: e.target.value })
                    }
                  />
                </label>
                <label>
                  风险维度
                  <input
                    className={`${inputClass} mt-1 w-full`}
                    value={draft.risk_group}
                    onChange={(e) =>
                      setDraft({ ...draft, risk_group: e.target.value })
                    }
                  />
                </label>
                <label>
                  优先级
                  <input
                    className={`${inputClass} mt-1 w-full`}
                    type="number"
                    value={draft.priority}
                    onChange={(e) =>
                      setDraft({ ...draft, priority: Number(e.target.value) })
                    }
                  />
                </label>
                <label>
                  结论
                  <select
                    className={`${inputClass} mt-1 w-full`}
                    value={draft.conclusion}
                    onChange={(e) =>
                      setDraft({
                        ...draft,
                        conclusion: e.target.value as RuleItem["conclusion"],
                      })
                    }
                  >
                    {conclusions.map((v) => (
                      <option key={v}>{v}</option>
                    ))}
                  </select>
                </label>
                <label>
                  加费比例
                  <input
                    className={`${inputClass} mt-1 w-full`}
                    type="number"
                    value={draft.extra_rate ?? ""}
                    onChange={(e) =>
                      setDraft({
                        ...draft,
                        extra_rate:
                          e.target.value === "" ? null : Number(e.target.value),
                      })
                    }
                  />
                </label>
                <label>
                  延期月数
                  <input
                    className={`${inputClass} mt-1 w-full`}
                    type="number"
                    value={draft.defer_months ?? ""}
                    onChange={(e) =>
                      setDraft({
                        ...draft,
                        defer_months:
                          e.target.value === "" ? null : Number(e.target.value),
                      })
                    }
                  />
                </label>
                <label>
                  除外部位
                  <input
                    className={`${inputClass} mt-1 w-full`}
                    value={draft.exclusion_part ?? ""}
                    onChange={(e) =>
                      setDraft({ ...draft, exclusion_part: e.target.value })
                    }
                  />
                </label>
              </div>
              <h3 className="font-semibold">触发条件</h3>
              {fields ? (
                <ConditionEditor
                  node={draft.condition_ast}
                  fields={fields}
                  onChange={(condition_ast) => {
                    setDraft({ ...draft, condition_ast });
                    setResult("");
                  }}
                />
              ) : (
                <p>字段字典加载失败，请检查后端连接。</p>
              )}
              <div>
                <h3 className="font-semibold">条件自测</h3>
                <p className="my-2 text-sm text-slate-500">
                  填写测试信息，查看当前条件是否命中。
                </p>
                {fields && (
                  <SelfTestFields
                    node={draft.condition_ast}
                    dictionary={fields}
                    values={profile}
                    onChange={(values) => {
                      setProfile(values);
                      setResult("");
                    }}
                  />
                )}
                <button
                  disabled={busy}
                  className={`${buttonClass} mt-4`}
                  onClick={() =>
                    void act(async () => {
                      const test_profile: Record<string, unknown> = {};
                      for (const key of referencedFields(draft.condition_ast)) {
                        const value = profile[key]?.trim();
                        if (!value) continue;
                        const meta = fields?.fields.find(
                          (item) => item.field_key === key,
                        );
                        if (
                          meta?.value_type === "int" ||
                          meta?.value_type === "float"
                        ) {
                          const number = Number(value);
                          if (
                            !Number.isFinite(number) ||
                            (meta.value_type === "int" &&
                              !Number.isInteger(number))
                          ) {
                            throw new Error(`请填写有效的${meta.field_cn}`);
                          }
                          test_profile[key] = number;
                        } else if (meta?.value_type === "bool") {
                          test_profile[key] = value === "true";
                        } else if (meta?.value_type === "disease_list") {
                          test_profile[key] = value
                            .split(/[，,、]/)
                            .map((item) => item.trim())
                            .filter(Boolean);
                        } else {
                          test_profile[key] =
                            meta?.enum_options?.find(
                              (option) => String(option.value) === value,
                            )?.value ?? value;
                        }
                      }
                      const data = await apiRequest<unknown>(
                        "/api/v1/rules/self-test",
                        {
                          method: "POST",
                          body: JSON.stringify({
                            rule_code: draft.rule_code,
                            condition_ast: draft.condition_ast,
                            test_profile,
                          }),
                        },
                      );
                      setResult(JSON.stringify(data, null, 2));
                    })
                  }
                >
                  运行自测
                </button>
              </div>
              <div className="grid grid-cols-2 gap-4">
                <label className="text-sm">
                  操作人
                  <input
                    className={`${inputClass} mt-1 w-full`}
                    value={operator}
                    onChange={(e) => setOperator(e.target.value)}
                  />
                </label>
                <label className="text-sm">
                  修改原因
                  <input
                    className={`${inputClass} mt-1 w-full`}
                    value={reason}
                    onChange={(e) => setReason(e.target.value)}
                  />
                </label>
              </div>
              <div className="flex gap-3">
                <button
                  disabled={busy}
                  className={buttonClass}
                  onClick={() =>
                    void act(async () => {
                      const data = await apiRequest<unknown>(
                        `/api/v1/rules/${draft.rule_code}/what-if`,
                        { method: "POST", body: JSON.stringify(payload()) },
                      );
                      setImpact(JSON.stringify(data));
                      impactDialog.current?.showModal();
                    })
                  }
                >
                  变更影响回测
                </button>
                <button
                  disabled={busy || !reason.trim() || !operator.trim()}
                  className={buttonClass}
                  onClick={() =>
                    void act(async () => {
                      await apiRequest(`/api/v1/rules/${draft.rule_code}`, {
                        method: "PUT",
                        body: JSON.stringify(payload()),
                      });
                      setDraft(null);
                      setMessage("规则已保存");
                      await loadRules();
                    })
                  }
                >
                  保存规则
                </button>
              </div>
              {result && <ResultViewer value={result} />}
              <dialog ref={impactDialog} aria-label="规则变更影响" className="m-auto w-[34rem] max-w-[90vw] rounded-xl p-5 backdrop:bg-slate-900/40">
                {impact && <ResultViewer value={impact} />}
                <form method="dialog" className="mt-4 flex items-center justify-between gap-3">
                  <span className="text-sm text-slate-600">本次回测未修改规则或历史案件。</span>
                  <button className={buttonClass}>返回编辑</button>
                </form>
              </dialog>
            </div>
          )}
        </main>
      </div>
    </div>
  );
}
