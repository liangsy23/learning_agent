import com.android.apksig.ApkSigner;
import com.android.apksig.ApkVerifier;
import com.android.apksig.KeyConfig;
import java.io.*;
import java.nio.file.*;
import java.security.*;
import java.security.cert.X509Certificate;
import java.util.*;
import java.util.zip.*;

/** Build helper only. The private key and the helper never enter the Android application. */
public final class SignApk {
    private static void sign(File input, File output, Path dir) throws Exception {
        char[] password = Files.readString(dir.resolve("store.pass")).strip().toCharArray();
        KeyStore store = KeyStore.getInstance("PKCS12");
        PrivateKey key;
        try (InputStream in = Files.newInputStream(dir.resolve("alan-tablet.p12"))) {
            store.load(in, password);
            key = (PrivateKey) store.getKey("tablet", password);
        } finally {
            Arrays.fill(password, '\0');
        }
        X509Certificate certificate = (X509Certificate) store.getCertificate("tablet");
        var config = new ApkSigner.SignerConfig.Builder("tablet", new KeyConfig.Jca(key), List.of(certificate)).build();
        new ApkSigner.Builder(List.of(config))
                .setInputApk(input).setOutputApk(output).setMinSdkVersion(26)
                .setV1SigningEnabled(false).setV2SigningEnabled(true)
                .setV3SigningEnabled(true).setV4SigningEnabled(false)
                .setAlignmentPreserved(false).setDebuggableApkPermitted(false).build().sign();
        var result = new ApkVerifier.Builder(output).setMinCheckedPlatformVersion(26).build().verify();
        if (!result.isVerified() || !result.isVerifiedUsingV2Scheme() || !result.isVerifiedUsingV3Scheme()
                || !result.getSignerCertificates().equals(List.of(certificate))) {
            throw new SecurityException("APK verification failed: " + result.getAllErrors());
        }
        System.out.println("Verified APK signatures v2 and v3 against the local certificate.");
    }

    // The Windows packager uses no native libraries. Check stored entries and the
    // resource table using their final offsets after signing, not pre-sign estimates.
    private static void checkZip(File apk) throws Exception {
        boolean dex = false, resources = false, manifest = false;
        try (RandomAccessFile in = new RandomAccessFile(apk, "r")) {
            long pos = in.length() - 22;
            in.seek(pos);
            if (Integer.reverseBytes(in.readInt()) != 0x06054b50) throw new IOException("Missing ZIP trailer");
            in.seek(pos + 10);
            int count = Short.toUnsignedInt(Short.reverseBytes(in.readShort()));
            in.seek(pos + 16);
            pos = Integer.toUnsignedLong(Integer.reverseBytes(in.readInt()));
            for (int i = 0; i < count; i++) {
                in.seek(pos);
                if (Integer.reverseBytes(in.readInt()) != 0x02014b50) throw new IOException("Invalid ZIP entry");
                in.seek(pos + 10);
                int method = Short.toUnsignedInt(Short.reverseBytes(in.readShort()));
                in.seek(pos + 28);
                int names = Short.toUnsignedInt(Short.reverseBytes(in.readShort()));
                int extras = Short.toUnsignedInt(Short.reverseBytes(in.readShort()));
                int comments = Short.toUnsignedInt(Short.reverseBytes(in.readShort()));
                in.seek(pos + 42);
                long local = Integer.toUnsignedLong(Integer.reverseBytes(in.readInt()));
                byte[] nameBytes = new byte[names];
                in.readFully(nameBytes);
                String name = new String(nameBytes, java.nio.charset.StandardCharsets.UTF_8);
                if (name.indexOf('\\') >= 0) throw new IOException("Invalid Android ZIP path: " + name);
                if (name.equals("resources.arsc")) resources = method == ZipEntry.STORED;
                if (name.equals("classes.dex")) dex = true;
                if (name.equals("AndroidManifest.xml")) manifest = true;
                if (method == ZipEntry.STORED) {
                    in.seek(local + 26);
                    int localName = Short.toUnsignedInt(Short.reverseBytes(in.readShort()));
                    int localExtras = Short.toUnsignedInt(Short.reverseBytes(in.readShort()));
                    if ((local + 30 + localName + localExtras) % 4 != 0) throw new IOException("Unaligned: " + name);
                }
                pos += 46L + names + extras + comments;
            }
            if (!resources || !dex || !manifest) throw new IOException("Missing resources, code or manifest");
            System.out.println("Checked " + count + " APK entries, including 4-byte resource alignment.");
        }
    }

    public static void main(String[] args) throws Exception {
        File out = new File(args[1]);
        sign(new File(args[0]), out, Path.of(args[2]));
        checkZip(out);
    }
}
