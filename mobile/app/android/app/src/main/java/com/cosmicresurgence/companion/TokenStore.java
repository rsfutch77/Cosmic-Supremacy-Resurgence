package com.cosmicresurgence.companion;

import android.content.Context;
import android.content.SharedPreferences;
import android.security.keystore.KeyGenParameterSpec;
import android.security.keystore.KeyProperties;
import android.util.Base64;
import android.util.Log;

import com.getcapacitor.JSObject;
import com.getcapacitor.Plugin;
import com.getcapacitor.PluginCall;
import com.getcapacitor.PluginMethod;
import com.getcapacitor.annotation.CapacitorPlugin;

import java.nio.charset.StandardCharsets;
import java.security.KeyStore;

import javax.crypto.Cipher;
import javax.crypto.KeyGenerator;
import javax.crypto.SecretKey;
import javax.crypto.spec.GCMParameterSpec;

/**
 * Keeps the sign-in's refresh token, encrypted with an AES key that lives in
 * the Android Keystore and never leaves it. A value that no longer decrypts,
 * as after a restore to another phone, reads as absent.
 */
@CapacitorPlugin(name = "TokenStore")
public class TokenStore extends Plugin {
    private static final String KEY_ALIAS = "cs_companion_tokens";
    private static final String PREFS = "cs_companion_tokens";
    private static final String CIPHER = "AES/GCM/NoPadding";
    private static final int TAG_BITS = 128;

    private SecretKey key() throws Exception {
        KeyStore ks = KeyStore.getInstance("AndroidKeyStore");
        ks.load(null);
        if (ks.containsAlias(KEY_ALIAS)) {
            return ((KeyStore.SecretKeyEntry) ks.getEntry(KEY_ALIAS, null)).getSecretKey();
        }
        KeyGenerator gen = KeyGenerator.getInstance(KeyProperties.KEY_ALGORITHM_AES, "AndroidKeyStore");
        gen.init(new KeyGenParameterSpec.Builder(KEY_ALIAS,
                KeyProperties.PURPOSE_ENCRYPT | KeyProperties.PURPOSE_DECRYPT)
                .setBlockModes(KeyProperties.BLOCK_MODE_GCM)
                .setEncryptionPaddings(KeyProperties.ENCRYPTION_PADDING_NONE)
                .build());
        return gen.generateKey();
    }

    private SharedPreferences prefs() {
        return getContext().getSharedPreferences(PREFS, Context.MODE_PRIVATE);
    }

    @PluginMethod
    public void set(PluginCall call) {
        String name = call.getString("name");
        String value = call.getString("value");
        if (name == null || value == null) {
            call.reject("name and value are required");
            return;
        }
        try {
            Cipher c = Cipher.getInstance(CIPHER);
            c.init(Cipher.ENCRYPT_MODE, key());
            byte[] sealed = c.doFinal(value.getBytes(StandardCharsets.UTF_8));
            String stored = Base64.encodeToString(c.getIV(), Base64.NO_WRAP) + ":"
                    + Base64.encodeToString(sealed, Base64.NO_WRAP);
            prefs().edit().putString(name, stored).apply();
            call.resolve();
        } catch (Exception e) {
            call.reject("could not keep the value", e);
        }
    }

    @PluginMethod
    public void get(PluginCall call) {
        String name = call.getString("name");
        JSObject out = new JSObject();
        String stored = name == null ? null : prefs().getString(name, null);
        if (stored != null) {
            try {
                String[] parts = stored.split(":", 2);
                Cipher c = Cipher.getInstance(CIPHER);
                c.init(Cipher.DECRYPT_MODE, key(),
                        new GCMParameterSpec(TAG_BITS, Base64.decode(parts[0], Base64.NO_WRAP)));
                byte[] plain = c.doFinal(Base64.decode(parts[1], Base64.NO_WRAP));
                out.put("value", new String(plain, StandardCharsets.UTF_8));
            } catch (Exception e) {
                Log.w("TokenStore", "a kept value no longer opens: " + e);
                prefs().edit().remove(name).apply();
            }
        }
        call.resolve(out);
    }

    @PluginMethod
    public void remove(PluginCall call) {
        String name = call.getString("name");
        if (name != null) {
            prefs().edit().remove(name).apply();
        }
        call.resolve();
    }
}
