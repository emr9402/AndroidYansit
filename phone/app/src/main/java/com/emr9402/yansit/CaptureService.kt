package com.emr9402.yansit

import android.app.Notification
import android.app.NotificationChannel
import android.app.NotificationManager
import android.app.Service
import android.content.Context
import android.content.Intent
import android.content.pm.ServiceInfo
import android.graphics.Bitmap
import android.graphics.PixelFormat
import android.hardware.display.DisplayManager
import android.media.ImageReader
import android.media.projection.MediaProjection
import android.media.projection.MediaProjectionManager
import android.os.Handler
import android.os.HandlerThread
import android.os.IBinder
import java.io.ByteArrayOutputStream
import java.net.Inet4Address
import java.net.NetworkInterface
import java.net.ServerSocket
import java.net.Socket
import java.util.concurrent.CopyOnWriteArrayList
import kotlin.concurrent.thread

class CaptureService : Service() {
    companion object {
        const val PORT = 8080
        @Volatile var running = false
        fun localIp(): String = try {
            NetworkInterface.getNetworkInterfaces().toList().flatMap { it.inetAddresses.toList() }
                .firstOrNull { !it.isLoopbackAddress && it is Inet4Address }?.hostAddress ?: "?"
        } catch (e: Exception) { "?" }
    }

    private var projection: MediaProjection? = null
    private var reader: ImageReader? = null
    private var server: ServerSocket? = null
    private var ht: HandlerThread? = null
    private val clients = CopyOnWriteArrayList<Socket>()
    @Volatile private var lastSent = 0L

    override fun onBind(i: Intent?): IBinder? = null

    override fun onStartCommand(intent: Intent?, flags: Int, startId: Int): Int {
        val nm = getSystemService(Context.NOTIFICATION_SERVICE) as NotificationManager
        nm.createNotificationChannel(NotificationChannel("yansit", "Yansıtma", NotificationManager.IMPORTANCE_LOW))
        val n = Notification.Builder(this, "yansit")
            .setContentTitle("Ekran yansıtılıyor")
            .setContentText("http://${localIp()}:$PORT")
            .setSmallIcon(android.R.drawable.ic_menu_camera).build()
        startForeground(1, n, ServiceInfo.FOREGROUND_SERVICE_TYPE_MEDIA_PROJECTION)

        val data = intent?.getParcelableExtra<Intent>("data")
        if (data == null) { stopSelf(); return START_NOT_STICKY }
        val mpm = getSystemService(Context.MEDIA_PROJECTION_SERVICE) as MediaProjectionManager
        val p = mpm.getMediaProjection(intent.getIntExtra("code", 0), data)
        projection = p
        ht = HandlerThread("cap").also { it.start() }
        val h = Handler(ht!!.looper)
        p.registerCallback(object : MediaProjection.Callback() {
            override fun onStop() { stopSelf() }
        }, h)

        val m = resources.displayMetrics
        val scale = 0.5f
        val w = (m.widthPixels * scale).toInt() and 1.inv()
        val hgt = (m.heightPixels * scale).toInt() and 1.inv()
        val r = ImageReader.newInstance(w, hgt, PixelFormat.RGBA_8888, 2)
        reader = r
        p.createVirtualDisplay("yansit", w, hgt, m.densityDpi,
            DisplayManager.VIRTUAL_DISPLAY_FLAG_AUTO_MIRROR, r.surface, null, h)
        r.setOnImageAvailableListener({ rd ->
            val img = rd.acquireLatestImage() ?: return@setOnImageAvailableListener
            try {
                val now = System.currentTimeMillis()
                if (clients.isEmpty() || now - lastSent < 80) return@setOnImageAvailableListener
                lastSent = now
                val pl = img.planes[0]
                val rowPad = pl.rowStride - pl.pixelStride * w
                val bmp = Bitmap.createBitmap(w + rowPad / pl.pixelStride, hgt, Bitmap.Config.ARGB_8888)
                bmp.copyPixelsFromBuffer(pl.buffer)
                val out = ByteArrayOutputStream()
                Bitmap.createBitmap(bmp, 0, 0, w, hgt).compress(Bitmap.CompressFormat.JPEG, 60, out)
                bmp.recycle()
                broadcast(out.toByteArray())
            } finally { img.close() }
        }, h)

        running = true
        thread(isDaemon = true) { serve() }
        return START_NOT_STICKY
    }

    private fun broadcast(jpg: ByteArray) {
        val head = "--frame\r\nContent-Type: image/jpeg\r\nContent-Length: ${jpg.size}\r\n\r\n".toByteArray()
        for (c in clients) {
            try {
                c.getOutputStream().apply { write(head); write(jpg); write("\r\n".toByteArray()); flush() }
            } catch (e: Exception) { clients.remove(c); try { c.close() } catch (_: Exception) {} }
        }
    }

    private fun serve() {
        try {
            val s = ServerSocket(PORT); server = s
            while (running) {
                val c = s.accept()
                thread(isDaemon = true) { handle(c) }
            }
        } catch (_: Exception) {}
    }

    private fun handle(c: Socket) {
        try {
            val line = c.getInputStream().bufferedReader().readLine() ?: return c.close()
            val o = c.getOutputStream()
            if (line.contains("/stream")) {
                o.write("HTTP/1.1 200 OK\r\nContent-Type: multipart/x-mixed-replace; boundary=frame\r\nCache-Control: no-cache\r\nConnection: close\r\n\r\n".toByteArray())
                o.flush()
                clients.add(c)
            } else {
                val html = "<!doctype html><meta name=viewport content='width=device-width'><title>AndroidYansit</title>" +
                    "<body style='margin:0;background:#000;display:flex;justify-content:center'>" +
                    "<img src='/stream' style='max-height:100vh;max-width:100vw'></body>"
                val b = html.toByteArray()
                o.write("HTTP/1.1 200 OK\r\nContent-Type: text/html; charset=utf-8\r\nContent-Length: ${b.size}\r\nConnection: close\r\n\r\n".toByteArray())
                o.write(b); o.flush(); c.close()
            }
        } catch (_: Exception) { try { c.close() } catch (_: Exception) {} }
    }

    override fun onDestroy() {
        running = false
        try { server?.close() } catch (_: Exception) {}
        clients.forEach { try { it.close() } catch (_: Exception) {} }
        clients.clear()
        try { reader?.close() } catch (_: Exception) {}
        try { projection?.stop() } catch (_: Exception) {}
        ht?.quitSafely()
        super.onDestroy()
    }
}
