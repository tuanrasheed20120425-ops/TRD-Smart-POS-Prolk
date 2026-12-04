package lk.trd.smartpos.scanner

import android.content.Context
import android.content.SharedPreferences
import android.net.ConnectivityManager
import android.net.Network
import android.net.NetworkCapabilities
import android.net.NetworkRequest
import android.os.Build
import android.os.Handler
import android.os.Looper
import android.os.SystemClock
import okhttp3.OkHttpClient
import okhttp3.Request
import okhttp3.Response
import okhttp3.WebSocket
import okhttp3.WebSocketListener
import org.json.JSONObject
import java.net.ConnectException
import java.net.SocketTimeoutException
import java.net.UnknownHostException
import java.util.UUID
import java.util.concurrent.TimeUnit

/**
 * One shared WebSocket connection to the TRD Smart POS server running on the Windows PC.
 * - authenticates with the pairing token from the QR code
 * - tries every PC address listed in the QR code (Wi-Fi, Ethernet, ...)
 * - binds the app to the Wi-Fi network (works even when the Wi-Fi has no internet)
 * - reconnects automatically (Wi-Fi drop, PC restart) with a growing delay
 * - protects against duplicate scans
 */
object PosConnection {

    enum class State { DISCONNECTED, CONNECTING, CONNECTED }
    enum class Submit { SENT, DUPLICATE, NOT_CONNECTED, EMPTY }

    interface Listener {
        fun onState(state: State, message: String)
        fun onResult(barcode: String, found: Boolean, name: String, price: Double, message: String)
    }

    private val main = Handler(Looper.getMainLooper())
    private val client = OkHttpClient.Builder()
        .pingInterval(15, TimeUnit.SECONDS)
        .connectTimeout(4, TimeUnit.SECONDS)
        .build()
    private val listeners = mutableSetOf<Listener>()
    private var prefs: SharedPreferences? = null
    private var cm: ConnectivityManager? = null

    private var socket: WebSocket? = null
    private var generation = 0
    private var authedGen = -1
    private var wantConnected = false
    private var retryDelay = 1500L
    private var lastCode = ""
    private var lastSeen = 0L

    var state = State.DISCONNECTED
        private set
    var message = "Not connected"
        private set
    /** true while the PC cannot be reached (used to show a clear warning). */
    var failing = false
        private set

    private var hosts: List<String> = emptyList()
    private var hostIndex = 0
    var port = 0
        private set
    private var token = ""
    private var deviceId = ""

    val host: String get() = hosts.getOrElse(hostIndex) { "" }
    val allHosts: String get() = hosts.joinToString(", ")
    val isPaired: Boolean get() = hosts.isNotEmpty() && token.isNotEmpty()
    val wantsConnection: Boolean get() = wantConnected

    private val retryRunnable = Runnable {
        if (wantConnected && state != State.CONNECTED) connect()
    }

    private val netCallback = object : ConnectivityManager.NetworkCallback() {
        override fun onAvailable(network: Network) {
            // Send our traffic over Wi-Fi even if the Wi-Fi has no internet (phone would
            // otherwise use mobile data and never reach the PC).
            try { cm?.bindProcessToNetwork(network) } catch (e: Exception) { /* ignore */ }
            main.post {
                if (wantConnected && state != State.CONNECTED) {
                    retryDelay = 1500L
                    connect()
                }
            }
        }

        override fun onLost(network: Network) {
            try { cm?.bindProcessToNetwork(null) } catch (e: Exception) { /* ignore */ }
        }
    }

    fun init(context: Context) {
        if (prefs != null) return
        val app = context.applicationContext
        val p = app.getSharedPreferences("trd_scanner", Context.MODE_PRIVATE)
        prefs = p
        ScanHistory.init(app)
        AppSettings.init(app)
        val saved = p.getString("hosts", null) ?: p.getString("host", "") ?: ""
        hosts = saved.split(",").map { it.trim() }.filter { it.isNotEmpty() }
        port = p.getInt("port", 0)
        token = p.getString("token", "") ?: ""
        deviceId = p.getString("device_id", null) ?: UUID.randomUUID().toString().also {
            p.edit().putString("device_id", it).apply()
        }
        try {
            cm = app.getSystemService(ConnectivityManager::class.java)
            cm?.requestNetwork(
                NetworkRequest.Builder().addTransportType(NetworkCapabilities.TRANSPORT_WIFI).build(),
                netCallback
            )
        } catch (e: Exception) {
            // not fatal: connection still works through the default network
        }
        if (isPaired && p.getBoolean("auto", true)) connect()
    }

    fun addListener(l: Listener) { listeners.add(l) }
    fun removeListener(l: Listener) { listeners.remove(l) }

    private fun setState(s: State, msg: String) {
        state = s
        message = msg
        listeners.toList().forEach { it.onState(s, msg) }
    }

    /** Called after scanning the pairing QR code. */
    fun pair(newHosts: List<String>, newPort: Int, newToken: String) {
        hosts = newHosts.map { it.trim() }.filter { it.isNotEmpty() }
        hostIndex = 0
        port = newPort
        token = newToken
        failing = false
        prefs?.edit()?.putString("hosts", hosts.joinToString(","))?.putInt("port", port)
            ?.putString("token", token)?.apply()
        connect()
    }

    fun connect() {
        if (!isPaired) {
            setState(State.DISCONNECTED, "Not paired yet")
            return
        }
        wantConnected = true
        prefs?.edit()?.putBoolean("auto", true)?.apply()
        main.removeCallbacks(retryRunnable)
        socket?.cancel()
        generation++
        val gen = generation
        val tried = host
        setState(State.CONNECTING, "Connecting to $tried:$port …")
        val request = try {
            Request.Builder().url("http://$tried:$port/").build()   // OkHttp upgrades this to a WebSocket
        } catch (e: IllegalArgumentException) {
            wantConnected = false
            setState(State.DISCONNECTED, "Invalid server address")
            return
        }
        socket = client.newWebSocket(request, object : WebSocketListener() {
            override fun onOpen(webSocket: WebSocket, response: Response) {
                val auth = JSONObject()
                    .put("type", "auth")
                    .put("token", token)
                    .put("device_id", deviceId)
                    .put("name", Build.MODEL ?: "Android phone")
                webSocket.send(auth.toString())
            }

            override fun onMessage(webSocket: WebSocket, text: String) {
                main.post { if (gen == generation) handle(webSocket, text) }
            }

            override fun onClosing(webSocket: WebSocket, code: Int, reason: String) {
                webSocket.close(1000, null)
                main.post {
                    if (gen == generation && code in 4001..4003) {
                        wantConnected = false      // POS rejected / replaced / disconnected us on purpose
                        prefs?.edit()?.putBoolean("auto", false)?.apply()
                    }
                }
            }

            override fun onClosed(webSocket: WebSocket, code: Int, reason: String) {
                main.post { if (gen == generation) lost("Disconnected from POS") }
            }

            override fun onFailure(webSocket: WebSocket, t: Throwable, response: Response?) {
                main.post {
                    if (gen == generation) {
                        failing = true
                        // never reached this address -> try the PC's next address next time
                        if (authedGen != gen && hosts.size > 1) hostIndex = (hostIndex + 1) % hosts.size
                        lost(describe(t, tried))
                    }
                }
            }
        })
    }

    private fun describe(t: Throwable, tried: String): String = when (t) {
        is SocketTimeoutException -> "No answer from $tried:$port (firewall / different Wi-Fi?)"
        is ConnectException -> "Connection to $tried:$port was refused or blocked"
        is UnknownHostException -> "Unknown address $tried"
        else -> "Cannot reach $tried:$port (${t.message ?: t.javaClass.simpleName})"
    }

    private fun handle(ws: WebSocket, text: String) {
        val j = try { JSONObject(text) } catch (e: Exception) { return }
        when (j.optString("type")) {
            "auth_ok" -> {
                retryDelay = 1500L
                failing = false
                authedGen = generation
                setState(State.CONNECTED, "Connected to ${j.optString("pos", "TRD Smart POS")}")
            }
            "auth_failed" -> {
                wantConnected = false
                failing = false
                prefs?.edit()?.putBoolean("auto", false)?.apply()
                generation++
                ws.close(1000, null)
                socket = null
                setState(State.DISCONNECTED, "Pairing rejected - scan the QR code again")
            }
            "result" -> {
                val code = j.optString("barcode")
                val found = j.optBoolean("found")
                val name = j.optString("name")
                val price = j.optDouble("price", 0.0)
                val msg = j.optString("message")
                val detail = if (!found) "Product not found" else if (price == 0.0) msg
                    else "$name  •  ${"%,.2f".format(price)}  •  $msg"
                ScanHistory.setResult(code, detail)
                listeners.toList().forEach { it.onResult(code, found, name, price, msg) }
            }
        }
    }

    private fun lost(msg: String) {
        socket = null
        if (wantConnected) {
            setState(State.CONNECTING, "$msg - retrying …")
            main.removeCallbacks(retryRunnable)
            main.postDelayed(retryRunnable, retryDelay)
            retryDelay = minOf(retryDelay * 2, 6000L)
        } else {
            setState(State.DISCONNECTED, msg)
        }
    }

    fun disconnect() {
        wantConnected = false
        failing = false
        prefs?.edit()?.putBoolean("auto", false)?.apply()
        generation++
        main.removeCallbacks(retryRunnable)
        socket?.close(1000, "bye")
        socket = null
        setState(State.DISCONNECTED, "Disconnected")
    }

    /** Sends a barcode to the POS. Camera scans are protected against duplicates for 2.5 s. */
    fun submit(raw: String, fromCamera: Boolean, qty: Int = 1): Submit {
        val code = raw.trim()
        if (code.isEmpty()) return Submit.EMPTY
        val now = SystemClock.elapsedRealtime()
        val window = if (fromCamera) 2500L else 800L
        val duplicate = code == lastCode && now - lastSeen < window
        lastCode = code
        lastSeen = now
        if (duplicate) return Submit.DUPLICATE
        val ws = socket
        val payload = JSONObject().put("type", "scan").put("barcode", code)
            .put("qty", qty.coerceIn(1, 999))
            .put("source", if (fromCamera) "camera" else "manual").toString()
        if (state != State.CONNECTED || ws == null || !ws.send(payload)) {
            ScanHistory.add(code, "Not sent - offline")
            return Submit.NOT_CONNECTED
        }
        ScanHistory.add(code, if (qty > 1) "Sent ×$qty" else "Sent")
        return Submit.SENT
    }
}
