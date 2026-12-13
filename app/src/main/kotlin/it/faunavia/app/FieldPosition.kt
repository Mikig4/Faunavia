package it.faunavia.app

import android.Manifest
import android.annotation.SuppressLint
import android.content.Context
import android.content.pm.PackageManager
import android.location.Location
import android.location.LocationListener
import android.location.LocationManager
import android.os.Bundle
import android.os.Looper
import androidx.activity.compose.rememberLauncherForActivityResult
import androidx.activity.result.contract.ActivityResultContracts
import androidx.compose.runtime.*
import androidx.compose.ui.platform.LocalContext
import androidx.lifecycle.Lifecycle
import androidx.lifecycle.LifecycleEventObserver
import androidx.lifecycle.compose.LocalLifecycleOwner
import it.faunavia.domain.GeoPoint

internal class ObserverPosition {
    var last by mutableStateOf<Location?>(null)
    var granted by mutableStateOf(false)
    var denied by mutableStateOf(false)
    var request: () -> Unit = {}
    fun near(time: Long): GeoPoint? = last?.takeIf { kotlin.math.abs(time - it.time) <= 30_000 }
        ?.let { GeoPoint(it.latitude, it.longitude) }
    val label get() = when {
        !granted -> if (denied) "GPS negato" else "Attiva GPS"
        near(System.currentTimeMillis()) != null -> "GPS attivo"
        else -> "Cerco GPS"
    }
}

@SuppressLint("MissingPermission")
@Composable internal fun rememberObserverPosition(): ObserverPosition {
    val context = LocalContext.current
    val owner = LocalLifecycleOwner.current
    val state = remember { ObserverPosition() }
    val permissions = arrayOf(Manifest.permission.ACCESS_FINE_LOCATION, Manifest.permission.ACCESS_COARSE_LOCATION)
    val grant = rememberLauncherForActivityResult(ActivityResultContracts.RequestMultiplePermissions()) {
        state.granted = it.values.any { allowed -> allowed }
        state.denied = !state.granted
    }
    state.request = { grant.launch(permissions) }
    DisposableEffect(owner, state.granted) {
        val manager = context.getSystemService(Context.LOCATION_SERVICE) as LocationManager
        val listener = object : LocationListener {
            override fun onLocationChanged(location: Location) {
                val last = state.last
                if (last == null || location.time >= last.time) state.last = location
            }
            @Deprecated("Legacy listener") override fun onStatusChanged(provider: String?, status: Int, extras: Bundle?) = Unit
            override fun onProviderEnabled(provider: String) = Unit
            override fun onProviderDisabled(provider: String) = Unit
        }
        fun stop() { runCatching { manager.removeUpdates(listener) }; state.last = null }
        fun start() {
            state.granted = permissions.any { context.checkSelfPermission(it) == PackageManager.PERMISSION_GRANTED }
            if (state.granted) {
                for (provider in listOf(LocationManager.NETWORK_PROVIDER, LocationManager.GPS_PROVIDER)) {
                    runCatching {
                        if (manager.isProviderEnabled(provider)) {
                            manager.getLastKnownLocation(provider)?.takeIf { System.currentTimeMillis() - it.time in 0..30_000 }
                                ?.let(listener::onLocationChanged)
                            manager.requestLocationUpdates(provider, 2000, 0f, listener, Looper.getMainLooper())
                        }
                    }
                }
            }
        }
        val observer = LifecycleEventObserver { _, event ->
            when (event) {
                Lifecycle.Event.ON_RESUME -> start()
                Lifecycle.Event.ON_PAUSE -> stop()
                else -> Unit
            }
        }
        owner.lifecycle.addObserver(observer)
        onDispose { owner.lifecycle.removeObserver(observer); stop() }
    }
    return state
}
