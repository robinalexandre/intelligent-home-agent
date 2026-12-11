import CoreGraphics
import Foundation
import HubCore
import ImageIO
import UniformTypeIdentifiers

/// A shared picture as the chat takes it. The formats the hub and the model read (JPEG, PNG,
/// GIF, WebP) go as they are when they fit the size limit; anything else (a HEIC from Photos, a
/// TIFF, a picture over the limit) is re-encoded as JPEG, the camera's orientation applied,
/// 2048 px on the long side at most, as the meal photos are (DESIGN §7.10).
public enum ShareImage {
    public static let longSide = 2048
    public static let quality = 0.82
    static let kept: Set<String> = ["image/jpeg", "image/png", "image/gif", "image/webp"]

    /// The picture to send, or `nil` when the data is not a picture ImageIO can read.
    public static func fitted(
        _ item: SharedItem, maxBytes: Int = ChatUpload.maxBytes, longSide: Int = longSide
    ) -> SharedItem? {
        guard case .file(let name, let mimetype, let data) = item, item.isImage else { return item }
        if kept.contains(mimetype.lowercased()), data.count <= maxBytes { return item }
        guard let jpeg = jpeg(data, longSide: longSide) else { return nil }
        return .file(name: renamed(name, extension: "jpg"), mimetype: "image/jpeg", data: jpeg)
    }

    static func jpeg(_ data: Data, longSide: Int = longSide, quality: Double = quality) -> Data? {
        guard let image = thumbnail(data, maxPixelSize: longSide) else { return nil }
        let output = NSMutableData()
        guard let destination = CGImageDestinationCreateWithData(output, UTType.jpeg.identifier as CFString, 1, nil) else {
            return nil
        }
        CGImageDestinationAddImage(destination, image, [kCGImageDestinationLossyCompressionQuality: quality] as CFDictionary)
        guard CGImageDestinationFinalize(destination) else { return nil }
        return output as Data
    }

    /// A decoded copy at most `maxPixelSize` on its long side, the orientation applied: the
    /// sheet's preview and the JPEG above.
    public static func thumbnail(_ data: Data, maxPixelSize: Int) -> CGImage? {
        guard let source = CGImageSourceCreateWithData(data as CFData, nil) else { return nil }
        let options: [CFString: Any] = [
            kCGImageSourceCreateThumbnailFromImageAlways: true,
            kCGImageSourceCreateThumbnailWithTransform: true,
            kCGImageSourceShouldCacheImmediately: true,
            kCGImageSourceThumbnailMaxPixelSize: maxPixelSize,
        ]
        return CGImageSourceCreateThumbnailAtIndex(source, 0, options as CFDictionary)
    }

    /// `IMG_0042.HEIC` → `IMG_0042.jpg`; a name without an extension gets one.
    static func renamed(_ name: String, extension ext: String) -> String {
        let stem = (name as NSString).deletingPathExtension
        return (stem.isEmpty ? "image" : stem) + "." + ext
    }
}
