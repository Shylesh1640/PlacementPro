import { useEffect, useRef, useState } from 'react'
import type { FaceDetector } from '@mediapipe/tasks-vision'

/** BlazeFace, loaded from files served by this app (no CDN). Frames never leave the browser. */
export async function createFaceDetector(): Promise<FaceDetector> {
  const { FaceDetector, FilesetResolver } = await import('@mediapipe/tasks-vision')
  const fileset = await FilesetResolver.forVisionTasks('/models/wasm')
  return FaceDetector.createFromOptions(fileset, {
    baseOptions: { modelAssetPath: '/models/blaze_face_short_range.tflite' },
    runningMode: 'VIDEO',
    minDetectionConfidence: 0.5,
  })
}

/** Reports a condition once after it has lasted `seconds`, and re-arms when it clears. */
export function debouncer(seconds: number, fire: (type: string) => void) {
  const since: Record<string, number> = {}
  const fired: Record<string, boolean> = {}
  return (type: string, active: boolean, now: number) => {
    if (!active) {
      delete since[type]
      fired[type] = false
      return
    }
    since[type] ??= now
    if (!fired[type] && now - since[type] >= seconds * 1000) {
      fired[type] = true
      fire(type)
    }
  }
}

export function useProctoring({ stream, debounceSeconds, onEvent, active }: {
  stream: MediaStream | null
  debounceSeconds: number
  onEvent: (type: string) => void
  active: boolean
}) {
  const videoRef = useRef<HTMLVideoElement>(null)
  const [faces, setFaces] = useState<number | null>(null)
  const [modelError, setModelError] = useState('')
  const handler = useRef(onEvent)
  handler.current = onEvent

  // Browser integrity signals.
  useEffect(() => {
    if (!active) return
    let last = 0
    const left = () => {
      if (Date.now() - last > 1500) handler.current('tab_switch') // blur and visibility fire together
      last = Date.now()
    }
    const visibility = () => { if (document.hidden) left() }
    const fullscreen = () => { if (!document.fullscreenElement) handler.current('fullscreen_exit') }
    const clipboard = (e: Event) => { e.preventDefault(); handler.current('copy_paste') }
    document.addEventListener('visibilitychange', visibility)
    window.addEventListener('blur', left)
    document.addEventListener('fullscreenchange', fullscreen)
    const blocked = ['copy', 'cut', 'paste']
    blocked.forEach((n) => document.addEventListener(n, clipboard))
    return () => {
      document.removeEventListener('visibilitychange', visibility)
      window.removeEventListener('blur', left)
      document.removeEventListener('fullscreenchange', fullscreen)
      blocked.forEach((n) => document.removeEventListener(n, clipboard))
    }
  }, [active])

  // Face count: 0 = absent, 2+ = multiple people.
  useEffect(() => {
    const video = videoRef.current
    if (!active || !stream || !video) return
    let detector: FaceDetector | null = null
    let timer: number | undefined
    let stopped = false
    const check = debouncer(debounceSeconds, (type) => handler.current(type))
    video.srcObject = stream
    video.play().catch(() => {})
    createFaceDetector().then((created) => {
      if (stopped) return created.close()
      detector = created
      timer = window.setInterval(() => {
        if (!detector || video.readyState < 2) return
        const now = performance.now()
        const count = detector.detectForVideo(video, now).detections.length
        setFaces(count)
        check('no_face', count === 0, now)
        check('multiple_faces', count >= 2, now)
      }, 500)
    }).catch(() => setModelError('Face detection could not start. Run `npm run setup` to install the model.'))
    return () => {
      stopped = true
      window.clearInterval(timer)
      detector?.close()
    }
  }, [active, stream, debounceSeconds])

  return { videoRef, faces, modelError }
}
