package com.example.erp.app

/**
 * A build with the node library (b98): the gomobile binding of `mobile-native/pn` (`pn.Pn`, `pn.Config`, `pn.Node`,
 * `pn.Store`, `pn.Interfaces`), compiled only when Gradle found the library and its SHA-256 matched `pn/pn-aar.sha256`.
 * Nothing here runs, and the Go library is not loaded, until the setting is on and a join starts. On a phone that
 * cannot load it (the library is arm64-v8a only) there is none: This phone says the connection is not in this version.
 */
internal object PnBinding {
    val go: PnGo? = if (!com.example.erp.core.PrivateNetwork.canLoad(android.os.Build.SUPPORTED_ABIS.toList())) null else object : PnGo {
        override fun setInterfaces(get: () -> String) = pn.Pn.setInterfaces { get() }

        // [readState], [writeState]: other names than pn.Store's own read and write, which would call themselves below.
        override fun start(config: PnGo.Config, readState: (String) -> ByteArray, writeState: (String, ByteArray) -> Unit): PnGo.Node {
            val c = pn.Config().apply {
                dir = config.dir
                controlURL = config.controlUrl
                authKey = config.authKey
                hostname = config.hostname
                host = config.host
                target = config.target
                upSeconds = config.upSeconds
            }
            val node = pn.Pn.start(c, object : pn.Store {
                override fun read(key: String): ByteArray = readState(key)
                override fun write(key: String, value: ByteArray) = writeState(key, value)
            })
            return object : PnGo.Node {
                override val port: Long = node.port
                override val secret: String = node.secret
                override fun close() = node.close()
                override fun leave() = node.leave()
            }
        }
    }
}
