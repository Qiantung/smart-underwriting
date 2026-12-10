import { Link } from "react-router-dom";
import { MessageSquareHeart, ShieldCheck, Smartphone } from "lucide-react";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";

/**
 * [成员 C 独占工作区入口] frontend/src/mobile/
 * M4：C端移动端 App（双入口首页、多轮对话与拍照上传体检报告、客户信息确认卡片、多险种对比、科普/资料清单、电子名片与整合导出）
 */
export function MobileApp() {
  return (
    <div className="mx-auto min-h-screen max-w-md bg-slate-50 p-4">
      <Card>
        <CardHeader>
          <div className="flex items-center justify-between">
            <Badge variant="default">M4 · 成员 C 独占目录</Badge>
            <Smartphone className="h-5 w-5 text-primary" />
          </div>
          <CardTitle className="mt-2 flex items-center gap-2 text-lg">
            <ShieldCheck className="h-5 w-5 text-primary" />
            瑞泰智核保 · 移动端骨架已就绪
          </CardTitle>
          <CardDescription>
            请在 <code>frontend/src/mobile/</code> 内开发 C 端移动端页面，类型定义直接从{" "}
            <code>@/types/contract</code> 导入。
          </CardDescription>
        </CardHeader>
        <CardContent className="space-y-3 text-sm text-slate-600">
          <div className="rounded-lg bg-slate-100 p-3">
            <p className="font-medium text-slate-800">核心模块开发清单：</p>
            <ul className="mt-1 list-inside list-disc space-y-1 text-xs">
              <li>双入口首页（5款分类产品卡 + 一键智能咨询）</li>
              <li>多轮对话流 + 拍照/上传《体检报告.pdf》 + 客户信息确认卡片</li>
              <li>核保结论 + 同病多险种红黄绿矩阵 + 科普/资料清单/人话解释</li>
              <li>销售人员电子名片设置 + 整合咨询文档勾选导出弹窗</li>
            </ul>
          </div>
          <div className="flex gap-2">
            <Button className="w-full" asChild>
              <Link to="/">
                <MessageSquareHeart className="h-4 w-4" />
                返回双端导航页
              </Link>
            </Button>
          </div>
        </CardContent>
      </Card>
    </div>
  );
}
