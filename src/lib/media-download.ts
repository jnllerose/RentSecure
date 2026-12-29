import { File, Paths } from 'expo-file-system';
import * as MediaLibrary from 'expo-media-library';
import { Linking, Platform } from 'react-native';

export type DownloadMediaKind = 'image' | 'video';

function buildSafeFilename(
  objectKey: string,
  kind: DownloadMediaKind
): string {
  const raw = objectKey.split('/').pop() || '';
  const cleaned = raw.replace(/[^A-Za-z0-9._-]/g, '_');
  const ext = kind === 'video' ? '.mp4' : '.jpg';
  if (cleaned && /\.(jpe?g|png|webp|mp4|mov)$/i.test(cleaned)) {
    return `rentsecure_${Date.now()}_${cleaned}`;
  }
  return `rentsecure_${kind}_${Date.now()}${ext}`;
}

/**
 * Downloads a signed media URL and saves it directly to the device gallery.
 * Falls back to opening the URL in the system browser on web or if the
 * native MediaLibrary module is unavailable.
 */
export async function downloadMediaToGallery(
  url: string,
  objectKey: string,
  kind: DownloadMediaKind
): Promise<{ savedToGallery: boolean; filename: string }> {
  const filename = buildSafeFilename(objectKey, kind);

  if (Platform.OS === 'web') {
    await Linking.openURL(url);
    return { savedToGallery: false, filename };
  }

  let tempFile: File | null = null;
  try {
    const permission = await MediaLibrary.requestPermissionsAsync(true, [
      kind === 'video' ? 'video' : 'photo',
    ]);
    if (!permission.granted) {
      throw new Error(
        'Gallery permission is required to save snapshots and video clips.'
      );
    }

    const dest = new File(Paths.cache, filename);
    tempFile = await File.downloadFileAsync(url, dest, { idempotent: true });
    await MediaLibrary.Asset.create(tempFile.uri);
    return { savedToGallery: true, filename };
  } catch (err) {
    const msg = err instanceof Error ? err.message : String(err);
    // If permission was explicitly denied, surface that clearly.
    if (msg.toLowerCase().includes('permission')) {
      throw err;
    }
    // If running in an older build without the native module, fall back to browser download.
    if (
      msg.includes('NativeModule') ||
      msg.includes('Cannot find native module')
    ) {
      await Linking.openURL(url);
      return { savedToGallery: false, filename };
    }
    throw err;
  } finally {
    if (tempFile) {
      try {
        tempFile.delete();
      } catch {}
    }
  }
}
