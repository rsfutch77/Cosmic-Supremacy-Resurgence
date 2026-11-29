package com.cosmicresurgence.companion;

import android.os.CancellationSignal;

import androidx.core.content.ContextCompat;
import androidx.credentials.ClearCredentialStateRequest;
import androidx.credentials.Credential;
import androidx.credentials.CredentialManager;
import androidx.credentials.CredentialManagerCallback;
import androidx.credentials.CustomCredential;
import androidx.credentials.GetCredentialRequest;
import androidx.credentials.GetCredentialResponse;
import androidx.credentials.exceptions.ClearCredentialException;
import androidx.credentials.exceptions.GetCredentialCancellationException;
import androidx.credentials.exceptions.GetCredentialException;

import com.getcapacitor.JSObject;
import com.getcapacitor.Plugin;
import com.getcapacitor.PluginCall;
import com.getcapacitor.PluginMethod;
import com.getcapacitor.annotation.CapacitorPlugin;
import com.google.android.libraries.identity.googleid.GetSignInWithGoogleOption;
import com.google.android.libraries.identity.googleid.GoogleIdTokenCredential;

/**
 * Asks Android's Credential Manager for a Google ID token for the project's
 * Web client. The page trades the token with Firebase, as the launcher does
 * with the one its browser login returns.
 */
@CapacitorPlugin(name = "GoogleSignIn")
public class GoogleSignIn extends Plugin {

    @PluginMethod
    public void signIn(PluginCall call) {
        String client = call.getString("client");
        if (client == null) {
            call.reject("client is required");
            return;
        }
        GetCredentialRequest request = new GetCredentialRequest.Builder()
                .addCredentialOption(new GetSignInWithGoogleOption.Builder(client).build())
                .build();
        CredentialManager.create(getContext()).getCredentialAsync(
                getActivity(), request, new CancellationSignal(),
                ContextCompat.getMainExecutor(getContext()),
                new CredentialManagerCallback<GetCredentialResponse, GetCredentialException>() {
                    @Override
                    public void onResult(GetCredentialResponse response) {
                        Credential got = response.getCredential();
                        if (got instanceof CustomCredential
                                && GoogleIdTokenCredential.TYPE_GOOGLE_ID_TOKEN_CREDENTIAL
                                        .equals(got.getType())) {
                            JSObject out = new JSObject();
                            out.put("idToken", GoogleIdTokenCredential
                                    .createFrom(got.getData()).getIdToken());
                            call.resolve(out);
                        } else {
                            call.reject("not a Google credential", "GOOGLE_REFUSED");
                        }
                    }

                    @Override
                    public void onError(GetCredentialException e) {
                        if (e instanceof GetCredentialCancellationException) {
                            call.reject("cancelled", "CANCELLED");
                        } else {
                            call.reject(e.getType() + ": " + e.getMessage(), "GOOGLE_REFUSED");
                        }
                    }
                });
    }

    // Forgets which Google account was chosen, so the next login asks again.
    @PluginMethod
    public void signOut(PluginCall call) {
        CredentialManager.create(getContext()).clearCredentialStateAsync(
                new ClearCredentialStateRequest(), new CancellationSignal(),
                ContextCompat.getMainExecutor(getContext()),
                new CredentialManagerCallback<Void, ClearCredentialException>() {
                    @Override
                    public void onResult(Void unused) {
                        call.resolve();
                    }

                    @Override
                    public void onError(ClearCredentialException e) {
                        call.resolve();
                    }
                });
    }
}
