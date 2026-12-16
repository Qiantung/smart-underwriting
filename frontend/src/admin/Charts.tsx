import { useEffect, useRef } from "react";
import * as echarts from "echarts";
import type { DashboardStatsResponse } from "@/types/contract";

export function DashboardCharts({ stats }: { stats: DashboardStatsResponse }) {
  const pieRef = useRef<HTMLDivElement>(null);
  const barRef = useRef<HTMLDivElement>(null);
  useEffect(() => {
    if (!pieRef.current || !barRef.current) return;
    const pie = echarts.init(pieRef.current);
    const bar = echarts.init(barRef.current);
    pie.setOption({
      tooltip: { trigger: "item" },
      legend: { bottom: 0 },
      series: [
        {
          type: "pie",
          radius: ["45%", "68%"],
          data: stats.conclusion_distribution.map((item) => ({
            name: item.conclusion,
            value: item.count,
          })),
        },
      ],
    });
    bar.setOption({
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
    <div className="mt-6 grid grid-cols-2 gap-5">
      <div className="rounded-xl border bg-white p-6">
        <h2 className="font-semibold">核保结论占比</h2>
        {stats.conclusion_distribution.length ? (
          <div ref={pieRef} className="h-72" />
        ) : (
          <>
            <p className="mt-5 text-sm text-slate-500">暂无案件数据</p>
            <div ref={pieRef} className="hidden" />
          </>
        )}
      </div>
      <div className="rounded-xl border bg-white p-6">
        <h2 className="font-semibold">险种咨询与核保</h2>
        <div ref={barRef} className="h-72" />
      </div>
    </div>
  );
}
