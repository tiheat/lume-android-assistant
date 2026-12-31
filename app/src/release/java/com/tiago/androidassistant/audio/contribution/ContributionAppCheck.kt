package com.tiago.androidassistant.audio.contribution

import com.google.firebase.FirebaseApp
import com.google.firebase.appcheck.FirebaseAppCheck
import com.google.firebase.appcheck.playintegrity.PlayIntegrityAppCheckProviderFactory

/**
 * Release: App Check só com Play Integrity (sem debug provider no APK). O fluxo real exige app
 * instalado pela Play (faixa interna) com SHA-256 do Play App Signing registrado no Firebase.
 */
internal object ContributionAppCheck {
    @Volatile
    private var installed = false

    fun install(app: FirebaseApp) {
        if (installed) return
        synchronized(this) {
            if (installed) return
            FirebaseAppCheck.getInstance(app).installAppCheckProviderFactory(
                PlayIntegrityAppCheckProviderFactory.getInstance(),
            )
            installed = true
        }
    }
}
