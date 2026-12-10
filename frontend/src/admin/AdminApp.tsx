import { Link } from "react-router-dom";
import { LayoutDashboard, Settings2 } from "lucide-react";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";

/**
 * [成员 D 独占工作区入口] frontend/src/admin/
 * M5：B端核保师 PC 管理后台（概览驾驶舱、683条规则管理、递归嵌套AST无代码编辑器 & 条件自测 & What-If回测、产品绑定、核保结论管理、人工复核审计台）
 */
export function AdminApp() {
  return (
    <div className="min-h-screen bg-slate-100 p-8">
      <div className="mx-auto max-w-5xl">
        <Card>
          <CardHeader>
            <div className="flex items-center justify-between">
              <Badge variant="success">M5 · 成员 D 独占目录 (shadcn/ui + ECharts)</Badge>
              <Settings2 className="h-5 w-5 text-primary" />
            </div>
            <CardTitle className="mt-2 flex items-center gap-2 text-xl">
              <LayoutDashboard className="h-6 w-6 text-primary" />
              智能预核保系统 · 核保师 PC 管理后台骨架已就绪
            </CardTitle>
            <CardDescription>
              请在 <code>frontend/src/admin/</code> 内开发 PC 端管理界面，所有数据结构已冻结于{" "}
              <code>@/types/contract</code>。
            </CardDescription>
          </CardHeader>
          <CardContent className="space-y-4 text-sm text-slate-600">
            <div className="grid gap-3 md:grid-cols-2">
              <div className="rounded-lg border bg-white p-4">
                <p className="font-semibold text-slate-800">基础必做工作台</p>
                <ul className="mt-2 list-inside list-disc space-y-1 text-xs">
                  <li>683 条规则分页筛选 + Excel 导入导出（编号 UW-CC-001~683）</li>
                  <li>任意深度递归嵌套 AST 无代码可视化规则编辑器 + 条件自测沙箱</li>
                  <li>产品管理（5款官方产品 + 单产品规则解绑/增绑配置）</li>
                  <li>核保结论多条件检索、详情弹窗与标准 PDF 报告预览下载</li>
                </ul>
              </div>
              <div className="rounded-lg border bg-white p-4">
                <p className="font-semibold text-slate-800">下游创新与合规亮点</p>
                <ul className="mt-2 list-inside list-disc space-y-1 text-xs">
                  <li>创新③：规则保存前“影响面回测沙箱（What-If）”对比弹窗</li>
                  <li>创新④：高风险/缺参数/未覆盖异常“人工复核改判工作台 + 监管审计时间轴”</li>
                  <li>创新⑤：基于 ECharts 的智能核保经营驾驶舱（概览 Dashboard）</li>
                </ul>
              </div>
            </div>
            <Button variant="outline" asChild>
              <Link to="/">返回双端导航页</Link>
            </Button>
          </CardContent>
        </Card>
      </div>
    </div>
  );
}
