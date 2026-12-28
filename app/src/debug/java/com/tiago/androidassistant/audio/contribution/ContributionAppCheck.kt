package com.tiago.androidassistant.audio.contribution

import com.google.firebase.FirebaseApp
import com.google.firebase.appcheck.FirebaseAppCheck
import com.google.firebase.appcheck.debug.DebugAppCheckProviderFactory

/** Debug/emulador: App Check com debug provider (token registrado fora do git). */
internal object ContributionAppCheck {
    @Volatile
    private var installed = false

    fun install(app: FirebaseApp) {
        if (installed) return
        synchronized(this) {
            if (installed) return
            FirebaseAppCheck.getInstance(app).installAppCheckProviderFactory(
                DebugAppCheckProviderFactory.getInstance(),
            )
            installed = true
        }
    }
}
