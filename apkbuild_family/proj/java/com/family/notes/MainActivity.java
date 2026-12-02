package com.family.notes;

import android.app.Activity;
import android.content.ContentValues;
import android.content.Intent;
import android.net.Uri;
import android.util.Log;
import android.os.Build;
import android.os.Bundle;
import android.os.Environment;
import android.provider.MediaStore;
import android.view.KeyEvent;
import android.webkit.JavascriptInterface;
import android.webkit.ValueCallback;
import android.webkit.WebChromeClient;
import android.webkit.WebSettings;
import android.webkit.WebView;
import android.webkit.WebViewClient;
import android.widget.Toast;
import java.io.ByteArrayOutputStream;
import java.io.File;
import java.io.FileOutputStream;
import java.io.InputStream;
import java.io.OutputStream;
import java.net.HttpURLConnection;
import java.net.Socket;
import java.net.URL;
import java.util.Arrays;
import java.util.Base64;
import java.util.Collections;
import javax.net.ssl.SNIHostName;
import javax.net.ssl.SSLParameters;
import javax.net.ssl.SSLSocket;
import javax.net.ssl.SSLSocketFactory;
import org.json.JSONObject;

public class MainActivity extends Activity {
    private WebView wv;
    private ValueCallback<Uri[]> fpCallback;
    private static final int REQ_FILE = 1001;

    @Override
    protected void onCreate(Bundle savedInstanceState) {
        super.onCreate(savedInstanceState);
        wv = new WebView(this);
        WebSettings ws = wv.getSettings();
        ws.setJavaScriptEnabled(true);
        ws.setDomStorageEnabled(true);
        ws.setAllowFileAccess(true);
        ws.setAllowFileAccessFromFileURLs(true);
        ws.setAllowUniversalAccessFromFileURLs(true);
        ws.setMixedContentMode(WebSettings.MIXED_CONTENT_ALWAYS_ALLOW);
        ws.setCacheMode(WebSettings.LOAD_DEFAULT);
        ws.setUserAgentString(ws.getUserAgentString() + " FamilyNotes/1.0");
        wv.setWebViewClient(new WebViewClient() {
            @Override
            public void onPageFinished(WebView view, String url) {
                view.evaluateJavascript("JSON.stringify({ih:innerHeight,sh:screen.height,dh:document.documentElement.clientHeight,bh:document.body.clientHeight,dpr:devicePixelRatio})",
                    new ValueCallback<String>() {
                        @Override public void onReceiveValue(String v) { Log.d("FamilyNotes", "viewport=" + v); }
                    });
            }
        });
        wv.setWebChromeClient(new WebChromeClient() {
            @Override
            public boolean onShowFileChooser(WebView view, ValueCallback<Uri[]> cb, FileChooserParams params) {
                fpCallback = cb;
                Intent i = new Intent(Intent.ACTION_GET_CONTENT);
                i.addCategory(Intent.CATEGORY_OPENABLE);
                i.setType("*/*");
                startActivityForResult(Intent.createChooser(i, "选择备份文件"), REQ_FILE);
                return true;
            }
        });
        wv.addJavascriptInterface(this, "AndroidDav");
        setContentView(wv);
        wv.loadUrl("file:///android_asset/www/index.html");
    }

    @Override
    protected void onActivityResult(int req, int res, Intent data) {
        if (req == REQ_FILE) {
            if (fpCallback != null) {
                Uri[] result = null;
                if (res == RESULT_OK && data != null && data.getData() != null) result = new Uri[]{data.getData()};
                fpCallback.onReceiveValue(result);
                fpCallback = null;
            }
            return;
        }
        super.onActivityResult(req, res, data);
    }

    /** 把 URL 中的中文/空格转成 %XX，保留 : / ? & = 等 ASCII 结构字符 */
    private static String encodeUrl(String url) throws Exception {
        StringBuilder sb = new StringBuilder();
        for (char c : url.toCharArray()) {
            if (c > 127 || c == ' ') {
                byte[] bs = String.valueOf(c).getBytes("UTF-8");
                for (byte b : bs) sb.append(String.format("%%%02X", b & 0xff));
            } else sb.append(c);
        }
        return sb.toString();
    }

    static class RawResult {
        int status; byte[] body;
        RawResult(int s, byte[] b) { status = s; body = b; }
    }

    private static int indexOf(byte[] data, byte[] needle, int from) {
        outer:
        for (int i = from; i <= data.length - needle.length; i++) {
            for (int j = 0; j < needle.length; j++) if (data[i + j] != needle[j]) continue outer;
            return i;
        }
        return -1;
    }

    private static byte[] decodeChunked(byte[] data) {
        ByteArrayOutputStream out = new ByteArrayOutputStream();
        byte[] crlf = "\r\n".getBytes();
        int pos = 0;
        try {
            while (pos < data.length) {
                int eol = indexOf(data, crlf, pos);
                if (eol < 0) break;
                String line = new String(data, pos, eol - pos, "ISO-8859-1").split(";")[0].trim();
                int size = Integer.parseInt(line, 16);
                pos = eol + 2;
                if (size == 0) break;
                out.write(data, pos, size);
                pos += size + 2;
            }
        } catch (Exception e) {}
        return out.toByteArray();
    }

    /** 原生 Socket 发 HTTP(S)，支持 PROPFIND/MKCOL 等 HttpURLConnection 不允许的方法 */
    private static RawResult rawRequest(String method, String url, String user, String pass, byte[] payload) throws Exception {
        URL u = new URL(url);
        String host = u.getHost();
        boolean https = "https".equalsIgnoreCase(u.getProtocol());
        int port = u.getPort() > 0 ? u.getPort() : (https ? 443 : 80);
        String path = u.getPath();
        if (path == null || path.isEmpty()) path = "/";
        if (u.getQuery() != null) path += "?" + u.getQuery();

        Socket sock;
        if (https) {
            SSLSocket ssl = (SSLSocket) SSLSocketFactory.getDefault().createSocket(host, port);
            SSLParameters params = ssl.getSSLParameters();
            params.setServerNames(Collections.singletonList(new SNIHostName(host)));
            ssl.setSSLParameters(params);
            sock = ssl;
        } else {
            sock = new Socket(host, port);
        }
        try {
            sock.setSoTimeout(25000);
            String auth = Base64.getEncoder().encodeToString((user + ":" + pass).getBytes("UTF-8"));
            StringBuilder sb = new StringBuilder();
            sb.append(method).append(' ').append(path).append(" HTTP/1.1\r\n");
            sb.append("Host: ").append(host).append(':').append(port).append("\r\n");
            sb.append("Authorization: Basic ").append(auth).append("\r\n");
            sb.append("Content-Type: application/json\r\n");
            sb.append("Accept: */*\r\n");
            sb.append("User-Agent: FamilyNotes/1.0\r\n");
            sb.append("Connection: close\r\n");
            if (payload != null) sb.append("Content-Length: ").append(payload.length).append("\r\n");
            sb.append("\r\n");
            OutputStream os = sock.getOutputStream();
            os.write(sb.toString().getBytes("UTF-8"));
            if (payload != null) os.write(payload);
            os.flush();

            ByteArrayOutputStream all = new ByteArrayOutputStream();
            InputStream is = sock.getInputStream();
            byte[] buf = new byte[8192];
            int n;
            while ((n = is.read(buf)) > 0) all.write(buf, 0, n);
            byte[] raw = all.toByteArray();
            int sep = indexOf(raw, "\r\n\r\n".getBytes(), 0);
            if (sep < 0) throw new Exception("HTTP 响应格式错误");
            String head = new String(raw, 0, sep, "ISO-8859-1");
            int st = Integer.parseInt(head.split("\r\n")[0].split(" ")[1]);
            byte[] resp = Arrays.copyOfRange(raw, sep + 4, raw.length);
            if (head.toLowerCase().contains("transfer-encoding: chunked")) resp = decodeChunked(resp);
            return new RawResult(st, resp);
        } finally {
            try { sock.close(); } catch (Exception ignore) {}
        }
    }

    /** JS 调用：WebDAV 请求（绕过 file:// 跨域） */
    @JavascriptInterface
    public void request(final int id, final String method, final String url,
                        final String user, final String pass, final String bodyB64) {
        new Thread(new Runnable() {
            @Override
            public void run() {
                int status = 0;
                String body = "", err = "";
                try {
                    byte[] payload = (bodyB64 == null || bodyB64.isEmpty()) ? null : Base64.getDecoder().decode(bodyB64);
                    RawResult r = rawRequest(method, encodeUrl(url), user, pass, payload);
                    status = r.status;
                    body = Base64.getEncoder().encodeToString(r.body);
                } catch (Exception e) {
                    err = String.valueOf(e.getMessage() == null ? e.toString() : e.getMessage());
                }
                String hint = "";
                if (status >= 400 && !body.isEmpty()) {
                    try {
                        String s = new String(Base64.getDecoder().decode(body), "UTF-8").replaceAll("\\s+", " ");
                        hint = " BODY=" + s.substring(0, Math.min(300, s.length()));
                    } catch (Exception ignore) {}
                }
                Log.d("FamilyNotesDAV", method + " " + url + " -> " + status + (err.isEmpty() ? "" : " ERR=" + err) + hint);
                final int st = status;
                final String b = body, e2 = err;
                wv.post(new Runnable() {
                    @Override
                    public void run() {
                        wv.evaluateJavascript("window.__davCb(" + id + "," + st + "," +
                                JSONObject.quote(b) + "," + JSONObject.quote(e2) + ")", null);
                    }
                });
            }
        }).start();
    }

    /** JS 调用：把备份 JSON 保存到下载目录 */
    @JavascriptInterface
    public void saveFile(final String name, final String bodyB64) {
        try {
            final byte[] data = Base64.getDecoder().decode(bodyB64);
            runOnUiThread(new Runnable() {
                @Override
                public void run() {
                    String where = "";
                    try {
                        if (Build.VERSION.SDK_INT >= 29) {
                            ContentValues cv = new ContentValues();
                            cv.put(MediaStore.Downloads.DISPLAY_NAME, name);
                            cv.put(MediaStore.Downloads.MIME_TYPE, "application/json");
                            cv.put(MediaStore.Downloads.RELATIVE_PATH, Environment.DIRECTORY_DOWNLOADS);
                            Uri uri = getContentResolver().insert(MediaStore.Downloads.EXTERNAL_CONTENT_URI, cv);
                            if (uri != null) {
                                OutputStream os = getContentResolver().openOutputStream(uri);
                                if (os != null) { os.write(data); os.flush(); os.close(); where = "下载目录"; }
                            }
                        }
                        if (where.isEmpty()) {
                            File dir = new File(Environment.getExternalStoragePublicDirectory(Environment.DIRECTORY_DOWNLOADS), "随意记");
                            if (!dir.exists() && !dir.mkdirs()) dir = getExternalFilesDir(Environment.DIRECTORY_DOWNLOADS);
                            File f = new File(dir, name);
                            FileOutputStream fos = new FileOutputStream(f);
                            fos.write(data); fos.flush(); fos.close();
                            where = f.getAbsolutePath();
                        }
                        Toast.makeText(MainActivity.this, "备份已保存：" + where, Toast.LENGTH_LONG).show();
                    } catch (Exception ex) {
                        Toast.makeText(MainActivity.this, "保存失败：" + ex.getMessage(), Toast.LENGTH_LONG).show();
                    }
                }
            });
        } catch (Exception e) {
            Toast.makeText(this, "备份数据错误：" + e.getMessage(), Toast.LENGTH_SHORT).show();
        }
    }

    @Override
    public void onBackPressed() {
        wv.evaluateJavascript("(function(){var e=document.getElementById('note-editor');" +
            "var m=document.querySelector('.mask.show');if(e&&e.style.display==='flex'){document.getElementById('ed-back').click();return 1}" +
            "if(m){m.classList.remove('show');return 1}return 0})()", new ValueCallback<String>() {
            @Override
            public void onReceiveValue(String value) {
                if (!"1".equals(value)) finish();
            }
        });
    }

    @Override
    protected void onDestroy() {
        if (wv != null) wv.destroy();
        super.onDestroy();
    }
}
