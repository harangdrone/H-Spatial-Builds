// hs-media (macOS): reads video frames and still images with the decoders of the operating system
// (AVFoundation, ImageIO) and writes them to standard output.
//
//   hs-media probe  <file>                                  -> one line of JSON
//   hs-media image  <file>                                  -> one record, RGB in the colours of the file, not rotated
//   hs-media frames <file> <tracks> <width> <height> <gray> <every> [<seconds> ...]
//       tracks: video track numbers counted from 0, joined by commas     width, height: 0 keeps the size of the video
//       gray: 1 = one channel, 0 = RGB       every: write every n-th frame (ignored when times are given)
//       with times (or @<file> with one time per line): one frame per time and track, in the order given
//
// Record: double seconds, uint32 track, uint32 width, uint32 height, uint32 channels (little endian), then the pixels.
// Exit code 0 = done, 2 = the file or the codec cannot be read on this computer (reason on standard error).
#import <AVFoundation/AVFoundation.h>
#import <Accelerate/Accelerate.h>
#import <CoreGraphics/CoreGraphics.h>
#import <ImageIO/ImageIO.h>
#include <unistd.h>

static char gLink[1024] = "";
static void cleanup(void) { if (gLink[0]) unlink(gLink); }
static void die(NSString *m) { fprintf(stderr, "%s\n", m.UTF8String); exit(2); }
static void put(const void *p, size_t n) { if (n && fwrite(p, 1, n, stdout) != n) exit(0); }

static void header(double t, uint32_t track, uint32_t w, uint32_t h, uint32_t c) {
    put(&t, 8); put(&track, 4); put(&w, 4); put(&h, 4); put(&c, 4);
}

static NSArray<AVAssetTrack *> *videoTracks(AVAsset *a) {
#pragma clang diagnostic push
#pragma clang diagnostic ignored "-Wdeprecated-declarations"
    return [a tracksWithMediaType:AVMediaTypeVideo];
#pragma clang diagnostic pop
}

static AVURLAsset *openAsset(NSString *path) {
    if (![[NSFileManager defaultManager] isReadableFileAtPath:path]) die(@"file not found");
    AVURLAsset *a = [AVURLAsset URLAssetWithURL:[NSURL fileURLWithPath:path] options:nil];
    if (videoTracks(a).count) return a;
    // a file name ending that the system does not know (.osv, .insv ...): open it through a link named .mp4
    NSString *tmp = [NSTemporaryDirectory() stringByAppendingPathComponent:
        [NSString stringWithFormat:@"hs-media-%d-%@.mp4", getpid(), [NSUUID UUID].UUIDString]];
    NSString *abs = [path hasPrefix:@"/"] ? path : [[NSFileManager defaultManager].currentDirectoryPath stringByAppendingPathComponent:path];
    if (symlink(abs.fileSystemRepresentation, tmp.fileSystemRepresentation) == 0) {
        strlcpy(gLink, tmp.fileSystemRepresentation, sizeof gLink);
        atexit(cleanup);
        a = [AVURLAsset URLAssetWithURL:[NSURL fileURLWithPath:tmp] options:nil];
        if (videoTracks(a).count) return a;
    }
    die(@"no video track can be read");
    return nil;
}

static NSString *fourcc(AVAssetTrack *t) {
    if (!t.formatDescriptions.count) return @"";
    FourCharCode c = CMFormatDescriptionGetMediaSubType((__bridge CMFormatDescriptionRef)t.formatDescriptions[0]);
    char s[5] = {(char)(c >> 24), (char)(c >> 16), (char)(c >> 8), (char)c, 0};
    return [NSString stringWithUTF8String:s] ?: @"";
}

static int probe(NSString *path) {
    AVURLAsset *a = openAsset(path);
    NSMutableArray *out = [NSMutableArray array];
    for (AVAssetTrack *t in videoTracks(a)) {
        CGAffineTransform m = t.preferredTransform;
        long rot = lround(atan2(m.b, m.a) * 180.0 / M_PI);
        BOOL ok = NO;
        if (t.formatDescriptions.count)
            ok = t.isDecodable;
        [out addObject:@{@"id": @(t.trackID), @"codec": fourcc(t), @"width": @((int)t.naturalSize.width), @"height": @((int)t.naturalSize.height),
                         @"duration": @(CMTimeGetSeconds(t.timeRange.duration)), @"start": @(CMTimeGetSeconds(t.timeRange.start)),
                         @"fps": @(t.nominalFrameRate), @"rotation": @(rot), @"decodable": @(ok)}];
    }
    NSData *d = [NSJSONSerialization dataWithJSONObject:@{@"tracks": out} options:0 error:nil];
    put(d.bytes, d.length); put("\n", 1);
    return 0;
}

static void emit(CMSampleBufferRef sb, uint32_t track, BOOL gray) {
    CVImageBufferRef pb = CMSampleBufferGetImageBuffer(sb);
    if (!pb) return;
    double t = CMTimeGetSeconds(CMSampleBufferGetPresentationTimeStamp(sb));
    CVPixelBufferLockBaseAddress(pb, kCVPixelBufferLock_ReadOnly);
    size_t w = CVPixelBufferGetWidth(pb), h = CVPixelBufferGetHeight(pb);
    if (gray) {
        const uint8_t *y = CVPixelBufferGetBaseAddressOfPlane(pb, 0);
        size_t stride = CVPixelBufferGetBytesPerRowOfPlane(pb, 0);
        header(t, track, (uint32_t)w, (uint32_t)h, 1);
        for (size_t r = 0; r < h; r++) put(y + r * stride, w);
    } else {
        vImage_Buffer src = {CVPixelBufferGetBaseAddress(pb), h, w, CVPixelBufferGetBytesPerRow(pb)};
        vImage_Buffer dst;
        if (vImageBuffer_Init(&dst, h, w, 24, kvImageNoFlags) != kvImageNoError) die(@"out of memory");
        vImageConvert_BGRA8888toRGB888(&src, &dst, kvImageNoFlags);
        header(t, track, (uint32_t)w, (uint32_t)h, 3);
        for (size_t r = 0; r < h; r++) put((uint8_t *)dst.data + r * dst.rowBytes, w * 3);
        free(dst.data);
    }
    CVPixelBufferUnlockBaseAddress(pb, kCVPixelBufferLock_ReadOnly);
}

static AVAssetReaderTrackOutput *reader(AVAsset *a, AVAssetTrack *t, int w, int h, BOOL gray, CMTimeRange range, AVAssetReader **out) {
    NSError *e = nil;
    AVAssetReader *r = [AVAssetReader assetReaderWithAsset:a error:&e];
    if (!r) die([NSString stringWithFormat:@"cannot read the video: %@", e.localizedDescription]);
    NSMutableDictionary *s = [NSMutableDictionary dictionary];
    s[(id)kCVPixelBufferPixelFormatTypeKey] = @(gray ? kCVPixelFormatType_420YpCbCr8BiPlanarFullRange : kCVPixelFormatType_32BGRA);
    if (w > 0 && h > 0) { s[(id)kCVPixelBufferWidthKey] = @(w); s[(id)kCVPixelBufferHeightKey] = @(h); }
    AVAssetReaderTrackOutput *o = [AVAssetReaderTrackOutput assetReaderTrackOutputWithTrack:t outputSettings:s];
    o.alwaysCopiesSampleData = NO;
    if (![r canAddOutput:o]) die(@"this video format cannot be decoded on this computer");
    [r addOutput:o];
    if (CMTIMERANGE_IS_VALID(range)) r.timeRange = range;
    if (![r startReading]) die([NSString stringWithFormat:@"this video cannot be decoded on this computer: %@", r.error.localizedDescription]);
    *out = r;
    return o;
}

static int frames(NSArray<NSString *> *args) {
    if (args.count < 6) die(@"usage");
    AVURLAsset *a = openAsset(args[0]);
    NSArray<AVAssetTrack *> *vt = videoTracks(a);
    NSMutableArray<NSNumber *> *tracks = [NSMutableArray array];
    for (NSString *s in [args[1] componentsSeparatedByString:@","]) {
        int i = s.intValue;
        if (i < 0 || i >= (int)vt.count) die(@"no such video track");
        [tracks addObject:@(i)];
    }
    int w = args[2].intValue, h = args[3].intValue, every = MAX(1, args[5].intValue);
    BOOL gray = args[4].intValue != 0;
    NSMutableArray<NSNumber *> *times = [NSMutableArray array];
    for (NSUInteger i = 6; i < args.count; i++) {
        if ([args[i] hasPrefix:@"@"]) {                      // a file with one time per line
            NSString *txt = [NSString stringWithContentsOfFile:[args[i] substringFromIndex:1] encoding:NSUTF8StringEncoding error:nil];
            if (!txt) die(@"cannot read the list of times");
            for (NSString *l in [txt componentsSeparatedByCharactersInSet:NSCharacterSet.newlineCharacterSet])
                if (l.length) [times addObject:@(l.doubleValue)];
        } else [times addObject:@(args[i].doubleValue)];
    }
    if (args.count == 6) {
        for (NSNumber *n in tracks) {
            AVAssetReader *r = nil;
            AVAssetReaderTrackOutput *o = reader(a, vt[n.intValue], w, h, gray, kCMTimeRangeInvalid, &r);
            long k = 0;
            for (;;) {
                @autoreleasepool {
                    CMSampleBufferRef sb = [o copyNextSampleBuffer];
                    if (!sb) break;
                    if (k++ % every == 0) emit(sb, n.unsignedIntValue, gray);
                    CFRelease(sb);
                }
            }
            if (r.status == AVAssetReaderStatusFailed) die([NSString stringWithFormat:@"decoding stopped: %@", r.error.localizedDescription]);
        }
        return 0;
    }
    for (NSNumber *tm in times) {
        double want = tm.doubleValue;
        for (NSNumber *n in tracks) {
            @autoreleasepool {
                AVAssetTrack *t = vt[n.intValue];
                double half = t.nominalFrameRate > 1 ? 0.45 / t.nominalFrameRate : 0.01;
                CMTimeRange range = CMTimeRangeMake(CMTimeMakeWithSeconds(MAX(0, want - half), 600000), CMTimeMakeWithSeconds(2 * half, 600000));
                AVAssetReader *r = nil;
                AVAssetReaderTrackOutput *o = reader(a, t, w, h, gray, range, &r);
                CMSampleBufferRef best = NULL; double bd = 1e9;
                for (;;) {
                    CMSampleBufferRef sb = [o copyNextSampleBuffer];
                    if (!sb) break;
                    double d = fabs(CMTimeGetSeconds(CMSampleBufferGetPresentationTimeStamp(sb)) - want);
                    if (CMSampleBufferGetImageBuffer(sb) && d < bd) { if (best) CFRelease(best); best = sb; bd = d; }
                    else CFRelease(sb);
                }
                if (r.status == AVAssetReaderStatusFailed) die([NSString stringWithFormat:@"decoding stopped: %@", r.error.localizedDescription]);
                if (best) { emit(best, n.unsignedIntValue, gray); CFRelease(best); }
            }
        }
    }
    return 0;
}

static int image(NSString *path) {
    CGImageSourceRef src = CGImageSourceCreateWithURL((__bridge CFURLRef)[NSURL fileURLWithPath:path], NULL);
    if (!src || CGImageSourceGetCount(src) == 0) die(@"this image cannot be read on this computer");
    CGImageRef im = CGImageSourceCreateImageAtIndex(src, CGImageSourceGetPrimaryImageIndex(src), NULL);
    if (!im) die(@"this image cannot be decoded on this computer");
    size_t w = CGImageGetWidth(im), h = CGImageGetHeight(im);
    // keep the colours of the file as they are (the caller converts them with the profile of the file)
    CGColorSpaceRef cs = CGImageGetColorSpace(im);
    if (!cs || CGColorSpaceGetModel(cs) != kCGColorSpaceModelRGB || !CGColorSpaceSupportsOutput(cs)) cs = CGColorSpaceCreateWithName(kCGColorSpaceSRGB);
    CGContextRef ctx = CGBitmapContextCreate(NULL, w, h, 8, w * 4, cs, (CGBitmapInfo)kCGImageAlphaNoneSkipLast | kCGBitmapByteOrderDefault);
    if (!ctx) die(@"out of memory");
    uint8_t *p = CGBitmapContextGetData(ctx);
    size_t stride = CGBitmapContextGetBytesPerRow(ctx);
    memset(p, 0x5A, stride * h);                              // stays as it is when the picture data cannot be decoded
    CGContextSetInterpolationQuality(ctx, kCGInterpolationNone);
    CGContextDrawImage(ctx, CGRectMake(0, 0, w, h), im);
    BOOL drawn = NO;
    for (size_t r = 0; r < h && !drawn; r += MAX(1, h / 16))
        for (size_t x = 0; x < w * 4 && !drawn; x++)
            if (x % 4 != 3 && p[r * stride + x] != 0x5A) drawn = YES;
    if (!drawn) die(@"the picture data of this image cannot be decoded");
    uint8_t *row = malloc(w * 3);
    header(0, 0, (uint32_t)w, (uint32_t)h, 3);
    for (size_t r = 0; r < h; r++) {
        const uint8_t *s = p + r * stride;
        for (size_t x = 0; x < w; x++) { row[3 * x] = s[4 * x]; row[3 * x + 1] = s[4 * x + 1]; row[3 * x + 2] = s[4 * x + 2]; }
        put(row, w * 3);
    }
    return 0;
}

int main(int argc, const char *argv[]) {
    @autoreleasepool {
        NSMutableArray<NSString *> *a = [NSMutableArray array];
        for (int i = 2; i < argc; i++) [a addObject:[NSString stringWithUTF8String:argv[i]]];
        NSString *cmd = argc > 1 ? [NSString stringWithUTF8String:argv[1]] : @"";
        setvbuf(stdout, NULL, _IOFBF, 1 << 20);
        int rc = 2;
        if ([cmd isEqual:@"probe"] && a.count == 1) rc = probe(a[0]);
        else if ([cmd isEqual:@"image"] && a.count == 1) rc = image(a[0]);
        else if ([cmd isEqual:@"frames"]) rc = frames(a);
        else die(@"usage: hs-media probe|image|frames <file> ...");
        fflush(stdout);
        return rc;
    }
}
