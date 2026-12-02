/* Fernet 纯前端实现（Web Crypto API），与 Python cryptography.Fernet 互通
 * 密钥派生规则与 feigedi.py 的 _fernet() 完全一致：
 *   优先把字符串当标准 Fernet key（base64url 32字节），否则 SHA-256 派生。
 */
(function (global) {
  "use strict";

  function concat(arrays) {
    var len = 0, i;
    for (i = 0; i < arrays.length; i++) len += arrays[i].length;
    var out = new Uint8Array(len), pos = 0;
    for (i = 0; i < arrays.length; i++) { out.set(arrays[i], pos); pos += arrays[i].length; }
    return out;
  }
  function b64urlEncode(bytes) {
    var s = "";
    for (var i = 0; i < bytes.length; i += 0x8000) {
      s += String.fromCharCode.apply(null, bytes.subarray(i, i + 0x8000));
    }
    return btoa(s).replace(/\+/g, "-").replace(/\//g, "_");
  }
  function b64urlDecode(str) {
    var s = String(str).replace(/-/g, "+").replace(/_/g, "/");
    while (s.length % 4) s += "=";
    var raw = atob(s), out = new Uint8Array(raw.length);
    for (var i = 0; i < raw.length; i++) out[i] = raw.charCodeAt(i);
    return out;
  }
  function utf8(str) { return new TextEncoder().encode(str); }

  var _keyBytes = null, _enc = null, _sig = null;

  async function keyBytes(pass) {
    // 标准 Fernet key：44 字符 base64url，解码后 32 字节
    try {
      if (/^[A-Za-z0-9_-]{43}=?$/.test(pass)) {
        var b = b64urlDecode(pass);
        if (b.length === 32 && b64urlEncode(b).replace(/=+$/, "") === pass.replace(/=+$/, "")) return b;
      }
    } catch (e) {}
    return new Uint8Array(await crypto.subtle.digest("SHA-256", utf8(pass)));
  }

  async function setup(pass) {
    if (_keyBytes && _pass === pass) return;
    _pass = pass;
    _keyBytes = await keyBytes(pass);
    _enc = await crypto.subtle.importKey("raw", _keyBytes.subarray(16, 32), { name: "AES-CBC" }, false, ["encrypt", "decrypt"]);
    _sig = await crypto.subtle.importKey("raw", _keyBytes.subarray(0, 16), { name: "HMAC", hash: "SHA-256" }, false, ["sign", "verify"]);
  }
  var _pass = null;

  /** 加密 Uint8Array → base64url token 字符串（不含 ENC1: 前缀） */
  async function encryptBytes(plain, pass) {
    await setup(pass);
    var iv = crypto.getRandomValues(new Uint8Array(16));
    var ts = new Uint8Array(8), t = Math.floor(Date.now() / 1000);
    for (var i = 7; i >= 0; i--) { ts[i] = t & 255; t = Math.floor(t / 256); }
    var ct = new Uint8Array(await crypto.subtle.encrypt({ name: "AES-CBC", iv: iv }, _enc, plain));
    var data = concat([new Uint8Array([0x80]), ts, iv, ct]);
    var mac = new Uint8Array(await crypto.subtle.sign("HMAC", _sig, data));
    return b64urlEncode(concat([data, mac]));
  }

  /** 解密 base64url token 字符串 → Uint8Array */
  async function decryptBytes(tokenStr, pass) {
    await setup(pass);
    var token = b64urlDecode(tokenStr);
    if (token.length < 57 || token[0] !== 0x80) throw new Error("不是有效的 Fernet 数据");
    var data = token.subarray(0, token.length - 32);
    var mac = token.subarray(token.length - 32);
    var ok = await crypto.subtle.verify("HMAC", _sig, mac, data);
    if (!ok) throw new Error("密钥错误或数据已损坏");
    var iv = data.subarray(9, 25);
    return new Uint8Array(await crypto.subtle.decrypt({ name: "AES-CBC", iv: iv }, _enc, data.subarray(25)));
  }

  /** PC 端 encrypt_bytes: 无密钥返回原字节；有密钥加 ENC1: 前缀 */
  async function seal(plain, pass) {
    if (!pass) return plain;
    var token = await encryptBytes(plain, pass);
    return concat([utf8("ENC1:"), utf8(token)]);
  }
  /** PC 端 decrypt_bytes: 无 ENC1: 前缀原样返回 */
  async function unseal(blob, pass) {
    var head = new Uint8Array(5);
    for (var i = 0; i < 5; i++) head[i] = blob[i];
    if (new TextDecoder().decode(head) !== "ENC1:") return blob;
    if (!pass) throw new Error("数据已加密，请先在设置中填写与电脑端相同的密钥");
    return await decryptBytes(new TextDecoder().decode(blob.subarray(5)), pass);
  }

  var api = { seal: seal, unseal: unseal, encryptBytes: encryptBytes, decryptBytes: decryptBytes,
              b64urlEncode: b64urlEncode, b64urlDecode: b64urlDecode, utf8: utf8, concat: concat };
  global.FernetJS = api;
  if (typeof module !== "undefined" && module.exports) module.exports = api;
})(typeof window !== "undefined" ? window : globalThis);
