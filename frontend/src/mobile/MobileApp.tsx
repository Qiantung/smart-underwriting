import { useEffect } from 'react'
import { Capacitor } from '@capacitor/core'
import { Camera, CameraResultType, CameraSource } from '@capacitor/camera'
import { Directory, Filesystem } from '@capacitor/filesystem'
import { Share } from '@capacitor/share'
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

async function shareFile(blob: Blob, filename: string) {
  const data = await new Promise<string>((resolve, reject) => {
    const reader = new FileReader()
    reader.onload = () => resolve(String(reader.result).split(',')[1])
    reader.onerror = () => reject(reader.error)
    reader.readAsDataURL(blob)
  })
  const safeName = filename.replace(/[\\/:*?"<>|]/g, '_')
  const { uri } = await Filesystem.writeFile({
    path: safeName,
    data,
    directory: Directory.Cache,
  })
  try {
    await Share.share({ title: filename, url: uri, dialogTitle: '保存或转发文件' })
  } catch (error) {
    if (!(error instanceof Error) || !/cancel/i.test(error.message)) throw error
  }
}

async function pickPhoto(fromCamera: boolean) {
  const photo = await Camera.getPhoto({
    resultType: CameraResultType.Uri,
    source: fromCamera ? CameraSource.Camera : CameraSource.Photos,
    quality: 85,
    saveToGallery: false,
  })
  if (!photo.webPath) throw new Error('未能读取图片')
  const response = await fetch(photo.webPath)
  if (!response.ok) throw new Error('未能读取图片')
  const blob = await response.blob()
  const format = photo.format === 'png' ? 'png' : 'jpeg'
  return new File([blob], '体检影像-' + Date.now() + '.' + format, { type: 'image/' + format })
}

const nativeHost = window as Window & {
  __WILLOW_NATIVE__?: { isNative: boolean; shareFile: typeof shareFile; pickPhoto: typeof pickPhoto }
}
if (Capacitor.isNativePlatform()) nativeHost.__WILLOW_NATIVE__ = { isNative: true, shareFile, pickPhoto }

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

