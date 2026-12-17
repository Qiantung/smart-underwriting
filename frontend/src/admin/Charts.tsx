import { useEffect, useRef } from "react";
import * as echarts from "echarts/core";
import { BarChart, PieChart } from "echarts/charts";
import {
  GridComponent,
  LegendComponent,
  TooltipComponent,
} from "echarts/components";
import { CanvasRenderer } from "echarts/renderers";
import type { DashboardStatsResponse } from "@/types/contract";

echarts.use([
  PieChart,
  BarChart,
  TooltipComponent,
  LegendComponent,
  GridComponent,
  CanvasRenderer,
]);

function conclusionColor(conclusion: string) {
  if (conclusion.includes("拒保")) return "#b96c5b";
  if (conclusion.includes("延期")) return "#d4a454";
  if (conclusion.includes("加费") || conclusion.includes("除外")) return "#8e8956";
  if (conclusion.includes("标准")) return "#1e654b";
  return "#607f75";
}

export function DashboardCharts({ stats }: { stats: DashboardStatsResponse }) {
  const pieRef = useRef<HTMLDivElement>(null);
  const barRef = useRef<HTMLDivElement>(null);
  useEffect(() => {
    if (!pieRef.current || !barRef.current) return;
    const pie = echarts.init(pieRef.current);
    const bar = echarts.init(barRef.current);
    const colors = ["#1e654b", "#8cae97", "#d4a454", "#b96c5b", "#607f75"];
    pie.setOption({
      color: colors,
      tooltip: { trigger: "item" },
      series: [
        {
          type: "pie",
          radius: ["45%", "68%"],
          data: stats.conclusion_distribution.map((item) => ({
            name: item.conclusion,
            value: item.count,
            itemStyle: { color: conclusionColor(item.conclusion) },
          })),
        },
      ],
    });
    bar.setOption({
      color: colors,
      tooltip: { trigger: "axis" },
      legend: {},
      grid: { left: 40, right: 20, bottom: 40 },
      xAxis: {
        type: "category",
        data: stats.category_funnel.map((item) => item.product_category),
      },
      yAxis: { type: "value", minInterval: 1 },
      series: [
        {
          name: "咨询",
          type: "bar",
          data: stats.category_funnel.map((item) => item.sessions_count),
        },
        {
          name: "已评估",
          type: "bar",
          data: stats.category_funnel.map((item) => item.evaluated_count),
        },
        {
          name: "可承保",
          type: "bar",
          data: stats.category_funnel.map((item) => item.insurable_count),
        },
      ],
    });
    const resize = () => {
      pie.resize();
      bar.resize();
    };
    window.addEventListener("resize", resize);
    return () => {
      window.removeEventListener("resize", resize);
      pie.dispose();
      bar.dispose();
    };
  }, [stats]);
  return (
    <div className="mt-6 grid gap-5 xl:grid-cols-2">
      <div className="rounded-xl border bg-white p-6">
        <h2 className="font-semibold">核保结论占比</h2>
        {stats.conclusion_distribution.length ? (
          <>
            <div ref={pieRef} className="h-64" />
            <ul className="space-y-2 text-sm text-slate-600">
              {stats.conclusion_distribution.map((item) => (
                <li
                  className="flex justify-between gap-4"
                  key={item.conclusion}
                >
                  <span>{item.conclusion}</span>
                  <span>
                    {item.count} 件 · {item.percentage}%
                  </span>
                </li>
              ))}
            </ul>
          </>
        ) : (
          <>
            <p className="mt-5 text-sm text-slate-500">暂无案件数据</p>
            <div ref={pieRef} className="hidden" />
          </>
        )}
      </div>
      <div className="rounded-xl border bg-white p-6">
        <h2 className="font-semibold">四大险种咨询与核保转化漏斗</h2>
        <div ref={barRef} className="h-72" />
      </div>
    </div>
  );
}
