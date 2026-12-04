package lk.trd.smartpos.scanner

import android.content.Context
import android.content.SharedPreferences
import android.os.Build
import android.os.VibrationEffect
import android.os.Vibrator
import android.os.VibratorManager
import android.view.LayoutInflater
import android.view.ViewGroup
import androidx.recyclerview.widget.RecyclerView
import lk.trd.smartpos.scanner.databinding.ItemHistoryBinding
import org.json.JSONArray
import org.json.JSONObject
import java.text.SimpleDateFormat
import java.util.Date
import java.util.Locale

/** Persistent list of the last 100 scans. */
object ScanHistory {
    data class Entry(val code: String, val time: Long, var status: String, var detail: String)

    private var prefs: SharedPreferences? = null
    private const val KEY = "history"
    private const val MAX = 100

    fun init(context: Context) {
        if (prefs == null) prefs = context.applicationContext.getSharedPreferences("trd_history", Context.MODE_PRIVATE)
    }

    fun all(): MutableList<Entry> {
        val out = mutableListOf<Entry>()
        try {
            val arr = JSONArray(prefs?.getString(KEY, "[]") ?: "[]")
            for (i in 0 until arr.length()) {
                val o = arr.getJSONObject(i)
                out.add(Entry(o.getString("c"), o.getLong("t"), o.optString("s"), o.optString("d")))
            }
        } catch (e: Exception) {
            // corrupted data -> start fresh
        }
        return out
    }

    private fun save(list: List<Entry>) {
        val arr = JSONArray()
        list.take(MAX).forEach {
            arr.put(JSONObject().put("c", it.code).put("t", it.time).put("s", it.status).put("d", it.detail))
        }
        prefs?.edit()?.putString(KEY, arr.toString())?.apply()
    }

    fun add(code: String, status: String) {
        val list = all()
        list.add(0, Entry(code, System.currentTimeMillis(), status, ""))
        save(list)
    }

    fun setResult(code: String, detail: String) {
        val list = all()
        list.firstOrNull { it.code == code && it.status.startsWith("Sent") }?.let {
            it.detail = detail
            save(list)
        }
    }

    fun clear() = save(emptyList())
}

class HistoryAdapter : RecyclerView.Adapter<HistoryAdapter.VH>() {
    private var items: List<ScanHistory.Entry> = emptyList()
    private val fmt = SimpleDateFormat("HH:mm:ss", Locale.getDefault())

    class VH(val b: ItemHistoryBinding) : RecyclerView.ViewHolder(b.root)

    fun submit(list: List<ScanHistory.Entry>) {
        items = list
        notifyDataSetChanged()
    }

    override fun onCreateViewHolder(parent: ViewGroup, viewType: Int) =
        VH(ItemHistoryBinding.inflate(LayoutInflater.from(parent.context), parent, false))

    override fun getItemCount() = items.size

    override fun onBindViewHolder(holder: VH, position: Int) {
        val e = items[position]
        holder.b.tvCode.text = e.code
        val extra = if (e.detail.isNotEmpty()) "  •  ${e.detail}" else ""
        holder.b.tvInfo.text = "${fmt.format(Date(e.time))}  •  ${e.status}$extra"
    }
}

/** Short vibration for scan feedback. */
fun Context.vibrateShort(ms: Long = 80) {
    try {
        val v: Vibrator = if (Build.VERSION.SDK_INT >= 31) {
            (getSystemService(Context.VIBRATOR_MANAGER_SERVICE) as VibratorManager).defaultVibrator
        } else {
            @Suppress("DEPRECATION")
            getSystemService(Context.VIBRATOR_SERVICE) as Vibrator
        }
        v.vibrate(VibrationEffect.createOneShot(ms, VibrationEffect.DEFAULT_AMPLITUDE))
    } catch (e: Exception) {
        // device has no vibrator - ignore
    }
}

/** User options shown on the home screen. */
object AppSettings {
    private var prefs: SharedPreferences? = null

    fun init(context: Context) {
        if (prefs == null) prefs = context.applicationContext.getSharedPreferences("trd_settings", Context.MODE_PRIVATE)
    }

    var beep: Boolean
        get() = prefs?.getBoolean("beep", true) ?: true
        set(v) { prefs?.edit()?.putBoolean("beep", v)?.apply() }

    var vibrate: Boolean
        get() = prefs?.getBoolean("vibrate", true) ?: true
        set(v) { prefs?.edit()?.putBoolean("vibrate", v)?.apply() }

    /** true = keep the camera open after each scan; false = return to the home screen after one scan. */
    var continuous: Boolean
        get() = prefs?.getBoolean("continuous", true) ?: true
        set(v) { prefs?.edit()?.putBoolean("continuous", v)?.apply() }
}
