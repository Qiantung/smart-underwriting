import { Suspense, lazy } from "react";
import { Capacitor } from "@capacitor/core";
import { BrowserRouter, Link, Navigate, Route, Routes } from "react-router-dom";
import { MonitorCog, Shield, Smartphone } from "lucide-react";
import { MobileApp } from "@/mobile/MobileApp";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Button } from "@/components/ui/button";
import { Badge } from "@/components/ui/badge";

const AdminApp = lazy(() => import("@/admin/AdminApp").then((m) => ({ default: m.AdminApp })));

function PortalLauncher() {
  if (Capacitor.isNativePlatform()) {
    return <Navigate to="/mobile" replace />;
  }
  return (
    <div className="flex min-h-screen items-center justify-center bg-slate-50 p-6">
      <Card className="w-full max-w-2xl">
        <CardHeader>
          <div className="flex items-center justify-between">
            <Badge variant="outline">全栈集成版 v1.0.0</Badge>
            <Shield className="h-5 w-5 text-primary" />
          </div>
          <CardTitle className="mt-2 text-2xl">瑞泰人寿 · 智能对话预核保系统</CardTitle>
          <CardDescription>
            一套前端仓库支持双端物理隔离并行开发：C 端移动端 App（Capacitor APK / PWA）与 B 端核保师 PC 管理后台。
          </CardDescription>
        </CardHeader>
        <CardContent className="grid gap-4 sm:grid-cols-2">
          <div className="flex flex-col justify-between rounded-xl border bg-white p-4">
            <div>
              <div className="flex items-center gap-2 font-semibold text-slate-900">
                <Smartphone className="h-5 w-5 text-primary" />
                C 端：客户 / 代理人移动端
              </div>
              <p className="mt-2 text-xs text-slate-500">
                独占目录：<code>src/mobile/</code>（成员 C 负责）
              </p>
            </div>
            <Button className="mt-4 w-full" asChild>
              <Link to="/mobile">进入移动端 (/mobile)</Link>
            </Button>
          </div>
          <div className="flex flex-col justify-between rounded-xl border bg-white p-4">
            <div>
              <div className="flex items-center gap-2 font-semibold text-slate-900">
                <MonitorCog className="h-5 w-5 text-primary" />
                B 端：核保师 PC 管理后台
              </div>
              <p className="mt-2 text-xs text-slate-500">
                独占目录：<code>src/admin/</code>（成员 D 负责）
              </p>
            </div>
            <Button variant="secondary" className="mt-4 w-full" asChild>
              <Link to="/admin">进入管理后台 (/admin)</Link>
            </Button>
          </div>
        </CardContent>
      </Card>
    </div>
  );
}

export default function App() {
  return (
    <BrowserRouter>
      <Routes>
        <Route path="/" element={<PortalLauncher />} />
        <Route path="/mobile/*" element={<MobileApp />} />
        <Route
          path="/admin/*"
          element={
            <Suspense fallback={<div className="p-8 text-center text-sm text-slate-500">正在加载管理后台…</div>}>
              <AdminApp />
            </Suspense>
          }
        />
        <Route path="*" element={<Navigate to="/" replace />} />
      </Routes>
    </BrowserRouter>
  );
}
