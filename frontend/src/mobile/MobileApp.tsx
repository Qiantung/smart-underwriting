import { useEffect } from 'react'
import { API_BASE_URL, USE_MOCK_DATA } from '@/lib/http'
import shell from './prototype/screen.html?raw'
import styles from './prototype/style.css?raw'
import data from './prototype/mock.js?raw'
import report from './prototype/report.js?raw'
import api from './prototype/api.js?raw'
import app from './prototype/app.js?raw'

const base = import.meta.env.BASE_URL + 'mobile-demo/assets'
const runtimeConfig = JSON.stringify({
  apiBase: API_BASE_URL,
  useMock: USE_MOCK_DATA,
}).replace(/</g, '\\u003c')

const documentText = shell
  .replace('/*STYLE*/', () => styles)
  .replace('/*DATA*/', () => data)
  .replace('/*REPORT*/', () => report)
  .replace('/*API*/', () => 'const mobileRuntimeConfig = ' + runtimeConfig + ';\n' + api)
  .replace('/*APP*/', () => app)
  .split('ASSET/').join(base + '/')

export function MobileApp() {
  useEffect(() => {
    const existingManifest = document.querySelector<HTMLLinkElement>('link[rel="manifest"]')
    const previousManifestHref = existingManifest?.getAttribute('href')
    const manifest = existingManifest ?? document.createElement('link')
    manifest.rel = 'manifest'
    manifest.href = import.meta.env.BASE_URL + 'mobile-demo/manifest.json'
    const icon = document.createElement('link')
    icon.rel = 'apple-touch-icon'
    icon.href = base + '/icon.png'
    if (!existingManifest) document.head.append(manifest)
    document.head.append(icon)
    return () => {
      if (!existingManifest) manifest.remove()
      else if (previousManifestHref == null) manifest.removeAttribute('href')
      else manifest.setAttribute('href', previousManifestHref)
      icon.remove()
    }
  }, [])
  return <iframe title="柳荫护家 · 移动端预核保" srcDoc={documentText}
    allow="camera; web-share"
    style={{display:'block', width:'100%', height:'100dvh', border:0}} />
}

export default MobileApp

