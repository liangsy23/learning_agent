package dev.learning.agent

import java.io.IOException
import java.net.Proxy
import java.net.ProxySelector
import java.net.SocketAddress
import java.net.URI

/** A loopback server belongs to this device (including an adb reverse tunnel).
 * Proxying it would address the proxy host's own localhost instead. */
internal class ServiceProxySelector(
    private val system: ProxySelector? = ProxySelector.getDefault(),
) : ProxySelector() {
    private fun local(uri: URI): Boolean = when (uri.host?.lowercase()?.removeSurrounding("[", "]")) {
        "localhost", "localhost.", "127.0.0.1", "::1", "0:0:0:0:0:0:0:1" -> true
        else -> false
    }

    override fun select(uri: URI): List<Proxy> =
        if (local(uri)) listOf(Proxy.NO_PROXY) else system?.select(uri) ?: listOf(Proxy.NO_PROXY)

    override fun connectFailed(uri: URI, sa: SocketAddress, ioe: IOException) {
        if (!local(uri)) system?.connectFailed(uri, sa, ioe)
    }
}
