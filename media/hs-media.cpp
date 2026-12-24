// hs-media (Windows): reads video frames and still images with the decoders of the operating system
// (Media Foundation, Windows Imaging Component) and writes them to standard output.
// Same commands and output as hs-media.m:
//
//   hs-media probe  <file>
//   hs-media image  <file>
//   hs-media frames <file> <tracks> <width> <height> <gray> <every> [<seconds> ... | @<file with one time per line>]
//
// Record: double seconds, uint32 track, uint32 width, uint32 height, uint32 channels (little endian), then the pixels.
// Exit code 0 = done, 2 = the file or the codec cannot be read on this computer (reason on standard error).
#define NOMINMAX
#include <windows.h>
#include <mfapi.h>
#include <mfidl.h>
#include <mfreadwrite.h>
#include <mferror.h>
#include <wincodec.h>
#include <dxgi.h>
#include <d3d10_1.h>
#include <d3d11.h>
#include <wrl/client.h>
#include <fcntl.h>
#include <io.h>
#include <cmath>
#include <cstdint>
#include <cstdio>
#include <cstdlib>
#include <fstream>
#include <string>
#include <vector>

using Microsoft::WRL::ComPtr;

[[noreturn]] static void die(const char *m, HRESULT hr = S_OK) {
    if (FAILED(hr)) fprintf(stderr, "%s (0x%08lX)\n", m, (unsigned long)hr); else fprintf(stderr, "%s\n", m);
    fflush(stderr);
    ExitProcess(2);
}
static void put(const void *p, size_t n) { if (n && fwrite(p, 1, n, stdout) != n) ExitProcess(0); }
static void header(double t, uint32_t track, uint32_t w, uint32_t h, uint32_t c) {
    put(&t, 8); put(&track, 4); put(&w, 4); put(&h, 4); put(&c, 4);
}

struct Track { DWORD stream; DWORD id; GUID sub; UINT32 w, h; double fps; UINT32 rot; };

// Plain letters only, for names that go into the JSON and the messages.
static std::string ascii(const WCHAR *c) {
    std::string name;
    for (; c && *c && name.size() < 100; c++) name += (*c >= 32 && *c < 127 && *c != '"' && *c != '\\') ? (char)*c : '?';
    return name;
}

// Direct3D 11 devices for the decoders of the graphics cards, one per card (a notebook often has two). The decoder of
// Windows reads H.265 larger than 4096 x 2304 only with one. Empty when this computer has none.
static std::vector<std::string> cardNames;                // name of each graphics card, in the order of deviceManagers()
static const std::vector<ComPtr<IMFDXGIDeviceManager>> &deviceManagers() {
    static std::vector<ComPtr<IMFDXGIDeviceManager>> all;
    static bool tried = false;
    if (tried) return all;
    tried = true;
    ComPtr<IDXGIFactory1> f;
    if (FAILED(CreateDXGIFactory1(IID_PPV_ARGS(&f)))) return all;
    for (UINT i = 0;; i++) {
        ComPtr<IDXGIAdapter1> ad;
        if (f->EnumAdapters1(i, &ad) == DXGI_ERROR_NOT_FOUND) break;
        DXGI_ADAPTER_DESC1 d = {};
        if (FAILED(ad->GetDesc1(&d)) || (d.Flags & DXGI_ADAPTER_FLAG_SOFTWARE)) continue;
        ComPtr<ID3D11Device> dev;
        if (FAILED(D3D11CreateDevice(ad.Get(), D3D_DRIVER_TYPE_UNKNOWN, NULL, D3D11_CREATE_DEVICE_VIDEO_SUPPORT | D3D11_CREATE_DEVICE_BGRA_SUPPORT,
                                     NULL, 0, D3D11_SDK_VERSION, &dev, NULL, NULL))) continue;
        ComPtr<ID3D10Multithread> mt;
        if (SUCCEEDED(dev.As(&mt))) mt->SetMultithreadProtected(TRUE);
        UINT token = 0;
        ComPtr<IMFDXGIDeviceManager> g;
        if (FAILED(MFCreateDXGIDeviceManager(&token, &g)) || FAILED(g->ResetDevice(dev.Get(), token))) continue;
        all.push_back(g);
        cardNames.push_back(ascii(d.Description));
    }
    return all;
}

// card = 0: as Windows opens it by itself. card = n: decode with the n-th graphics card (needed for large H.265).
// Returns an empty pointer when that card is not there or cannot open the file.
static ComPtr<IMFSourceReader> openReader(const wchar_t *path, bool processing, size_t card = 0) {
    ComPtr<IMFAttributes> a;
    MFCreateAttributes(&a, 4);
    a->SetUINT32(MF_READWRITE_ENABLE_HARDWARE_TRANSFORMS, TRUE);
    if (processing) a->SetUINT32(MF_SOURCE_READER_ENABLE_ADVANCED_VIDEO_PROCESSING, TRUE);
    ComPtr<IMFSourceReader> r;
    if (card) {
        const std::vector<ComPtr<IMFDXGIDeviceManager>> &all = deviceManagers();
        if (card > all.size()) return r;
        a->SetUnknown(MF_SOURCE_READER_D3D_MANAGER, all[card - 1].Get());
    }
    HRESULT hr = MFCreateSourceReaderFromURL(path, a.Get(), &r);
    if (FAILED(hr)) { if (card) { r.Reset(); return r; } die("this file cannot be opened on this computer", hr); }
    return r;
}

// Larger than the decoder of Windows reads without the graphics card.
static bool large(UINT32 w, UINT32 h) { return w > 4096 || h > 2304; }

// The ways to decode, in the order to try them: 0 = as Windows opens the file by itself, n = with the n-th graphics card.
// A large video goes to the graphics cards first and to the plain way last; any other video the other way round.
// HS_MEDIA_DECODE=plain or =card keeps only that way (for tests).
static std::vector<size_t> ways(bool big) {
    wchar_t f[16] = L"";
    GetEnvironmentVariableW(L"HS_MEDIA_DECODE", f, 16);
    bool plainOnly = !wcscmp(f, L"plain"), cardOnly = !wcscmp(f, L"card");
    std::vector<size_t> o;
    if (!big && !cardOnly) o.push_back(0);
    if (!plainOnly) for (size_t c = 1; c <= deviceManagers().size(); c++) o.push_back(c);
    if (big && !cardOnly) o.push_back(0);
    return o;
}

// Name of the decoder the reader uses for this stream after selectOutput ("" when it does not tell), and whether
// that decoder belongs to a graphics card.
static std::string decoderName(IMFSourceReader *r, DWORD stream, bool *hardware) {
    *hardware = false;
    ComPtr<IMFSourceReaderEx> ex;
    if (FAILED(r->QueryInterface(IID_PPV_ARGS(&ex)))) return "";
    for (DWORD i = 0; i < 8; i++) {
        GUID cat = {};
        ComPtr<IMFTransform> t;
        if (FAILED(ex->GetTransformForStream(stream, i, &cat, &t))) break;
        if (!IsEqualGUID(cat, MFT_CATEGORY_VIDEO_DECODER)) continue;
        std::string name;
        ComPtr<IMFAttributes> a;
        if (t && SUCCEEDED(t->GetAttributes(&a)) && a) {
            WCHAR *w = NULL;
            UINT32 n = 0;
            if (SUCCEEDED(a->GetAllocatedString(MFT_FRIENDLY_NAME_Attribute, &w, &n)) && w) { name = ascii(w); CoTaskMemFree(w); }
            if (SUCCEEDED(a->GetStringLength(MFT_ENUM_HARDWARE_URL_Attribute, &n))) *hardware = true;
        }
        return name.empty() ? "decoder without a name" : name;
    }
    return "";
}

static std::vector<Track> videoTracks(IMFSourceReader *r) {
    std::vector<Track> out;
    ComPtr<IMFMediaSource> src;
    ComPtr<IMFPresentationDescriptor> pd;
    if (SUCCEEDED(r->GetServiceForStream((DWORD)MF_SOURCE_READER_MEDIASOURCE, GUID_NULL, IID_PPV_ARGS(&src)))) src->CreatePresentationDescriptor(&pd);
    for (DWORD i = 0;; i++) {
        ComPtr<IMFMediaType> t;
        HRESULT hr = r->GetNativeMediaType(i, 0, &t);
        if (hr == MF_E_INVALIDSTREAMNUMBER) break;
        if (FAILED(hr)) continue;
        GUID major = {};
        t->GetGUID(MF_MT_MAJOR_TYPE, &major);
        if (major != MFMediaType_Video) continue;
        Track k = {i, i + 1, {}, 0, 0, 0, 0};
        t->GetGUID(MF_MT_SUBTYPE, &k.sub);
        MFGetAttributeSize(t.Get(), MF_MT_FRAME_SIZE, &k.w, &k.h);
        UINT32 n = 0, d = 0;
        if (SUCCEEDED(MFGetAttributeRatio(t.Get(), MF_MT_FRAME_RATE, &n, &d)) && d) k.fps = (double)n / d;
        k.rot = MFGetAttributeUINT32(t.Get(), MF_MT_VIDEO_ROTATION, 0);
        if (pd) {
            BOOL sel = FALSE;
            ComPtr<IMFStreamDescriptor> sd;
            if (SUCCEEDED(pd->GetStreamDescriptorByIndex(i, &sel, &sd))) sd->GetStreamIdentifier(&k.id);
        }
        out.push_back(k);
    }
    return out;
}

static double duration(IMFSourceReader *r) {
    PROPVARIANT v;
    PropVariantInit(&v);
    double s = 0;
    if (SUCCEEDED(r->GetPresentationAttribute((DWORD)MF_SOURCE_READER_MEDIASOURCE, MF_PD_DURATION, &v)) && v.vt == VT_UI8) s = v.uhVal.QuadPart / 1e7;
    PropVariantClear(&v);
    return s;
}

// Selects one video stream and asks for RGB32 (or NV12 for gray) at the wanted size. Returns false when no decoder accepts it.
static bool selectOutput(IMFSourceReader *r, const Track &k, UINT32 w, UINT32 h, bool gray, UINT32 *ow, UINT32 *oh) {
    r->SetStreamSelection((DWORD)MF_SOURCE_READER_ALL_STREAMS, FALSE);
    r->SetStreamSelection(k.stream, TRUE);
    ComPtr<IMFMediaType> t;
    MFCreateMediaType(&t);
    t->SetGUID(MF_MT_MAJOR_TYPE, MFMediaType_Video);
    t->SetGUID(MF_MT_SUBTYPE, gray ? MFVideoFormat_NV12 : MFVideoFormat_RGB32);
    if (w && h) MFSetAttributeSize(t.Get(), MF_MT_FRAME_SIZE, w, h);
    if (FAILED(r->SetCurrentMediaType(k.stream, NULL, t.Get()))) return false;
    ComPtr<IMFMediaType> cur;
    if (FAILED(r->GetCurrentMediaType(k.stream, &cur))) return false;
    MFGetAttributeSize(cur.Get(), MF_MT_FRAME_SIZE, ow, oh);
    return *ow && *oh;
}

static void emit(IMFSample *s, LONGLONG ts, uint32_t track, UINT32 w, UINT32 h, bool gray) {
    ComPtr<IMFMediaBuffer> b;
    if (FAILED(s->ConvertToContiguousBuffer(&b))) return;
    ComPtr<IMF2DBuffer> b2;
    BYTE *scan = NULL; LONG pitch = 0; BYTE *flat = NULL;
    bool two = SUCCEEDED(b.As(&b2)) && SUCCEEDED(b2->Lock2D(&scan, &pitch));
    if (!two) {
        DWORD len = 0;
        if (FAILED(b->Lock(&flat, NULL, &len))) return;
        scan = flat; pitch = gray ? (LONG)w : (LONG)w * 4;
    }
    header(ts / 1e7, track, w, h, gray ? 1 : 3);
    std::vector<uint8_t> row(w * 3);
    for (UINT32 y = 0; y < h; y++) {
        const BYTE *p = scan + (LONGLONG)pitch * y;
        if (gray) {                                         // NV12 luma is 16..235 here; write 0..255 like the macOS program
            for (UINT32 x = 0; x < w; x++) { int v = ((int)p[x] - 16) * 255 / 219; row[x] = (uint8_t)(v < 0 ? 0 : v > 255 ? 255 : v); }
            put(row.data(), w);
            continue;
        }
        for (UINT32 x = 0; x < w; x++) { row[3 * x] = p[4 * x + 2]; row[3 * x + 1] = p[4 * x + 1]; row[3 * x + 2] = p[4 * x]; }
        put(row.data(), row.size());
    }
    if (two) b2->Unlock2D(); else b->Unlock();
}

static std::string utf8(const wchar_t *s) {
    int n = WideCharToMultiByte(CP_UTF8, 0, s, -1, NULL, 0, NULL, NULL);
    std::string o(n > 0 ? n - 1 : 0, 0);
    if (n > 1) WideCharToMultiByte(CP_UTF8, 0, s, -1, &o[0], n, NULL, NULL);
    return o;
}

static int probe(const wchar_t *path) {
    ComPtr<IMFSourceReader> r = openReader(path, true);
    std::vector<Track> ts = videoTracks(r.Get());
    if (ts.empty()) die("no video track can be read");
    double dur = duration(r.Get());
    std::string j = "{\"tracks\":[";
    for (size_t i = 0; i < ts.size(); i++) {
        const Track &k = ts[i];
        char cc[5] = {(char)(k.sub.Data1 & 255), (char)((k.sub.Data1 >> 8) & 255), (char)((k.sub.Data1 >> 16) & 255), (char)((k.sub.Data1 >> 24) & 255), 0};
        for (int c = 0; c < 4; c++) { if (cc[c] < 32 || cc[c] > 126 || cc[c] == '"' || cc[c] == '\\') cc[c] = '?'; else if (cc[c] >= 'A' && cc[c] <= 'Z') cc[c] += 32; }
        std::string codec = cc;
        if (codec == "hevc" || codec == "hvc1" || codec == "hev1") codec = "hvc1";
        if (codec == "h264") codec = "avc1";
        UINT32 ow = 0, oh = 0;
        bool ok = false, card = false, hardware = false;
        std::string cardName, decoder;
        for (size_t c : ways(large(k.w, k.h))) {                           // the same order as the frames command
            ComPtr<IMFSourceReader> r2 = c ? openReader(path, true, c) : r;
            if (!r2) continue;
            std::vector<Track> t2 = videoTracks(r2.Get());
            if (i >= t2.size() || !selectOutput(r2.Get(), t2[i], 0, 0, false, &ow, &oh)) continue;
            ok = true;
            card = c != 0;
            if (c) cardName = cardNames[c - 1];
            decoder = decoderName(r2.Get(), t2[i].stream, &hardware);
            break;
        }
        // rotation: Media Foundation counts counter-clockwise; written here clockwise like the macOS program
        int rot = (int)((360 - (k.rot % 360)) % 360);
        if (rot > 180) rot -= 360;
        char buf[1024];
        snprintf(buf, sizeof buf, "%s{\"id\":%lu,\"codec\":\"%s\",\"width\":%u,\"height\":%u,\"duration\":%.6f,\"start\":0,\"fps\":%.6f,\"rotation\":%d,\"decodable\":%s,\"card\":%s,\"cardName\":\"%s\",\"decoder\":\"%s\",\"hardware\":%s,\"large\":%s}",
                 i ? "," : "", (unsigned long)k.id, codec.c_str(), k.w, k.h, dur, k.fps, rot, ok ? "true" : "false", card ? "true" : "false",
                 cardName.c_str(), decoder.c_str(), hardware ? "true" : "false", large(k.w, k.h) ? "true" : "false");
        j += buf;
    }
    j += "]}\n";
    put(j.data(), j.size());
    return 0;
}

static int frames(int argc, wchar_t **argv) {
    if (argc < 6) die("usage");
    const wchar_t *path = argv[0];
    std::vector<int> tracks;
    for (const wchar_t *p = argv[1]; *p;) { tracks.push_back(_wtoi(p)); while (*p && *p != L',') p++; if (*p == L',') p++; }
    UINT32 w = (UINT32)_wtoi(argv[2]), h = (UINT32)_wtoi(argv[3]);
    bool gray = _wtoi(argv[4]) != 0;
    int every = std::max(1, _wtoi(argv[5]));
    std::vector<double> times;
    for (int i = 6; i < argc; i++) {
        if (argv[i][0] == L'@') {
            std::ifstream f(argv[i] + 1);
            if (!f) die("cannot read the list of times");
            for (std::string l; std::getline(f, l);) if (!l.empty()) times.push_back(atof(l.c_str()));
        } else times.push_back(_wtof(argv[i]));
    }
    struct Open { ComPtr<IMFSourceReader> r; Track k; UINT32 w, h; };
    std::vector<Open> open;
    std::vector<Track> first = videoTracks(openReader(path, true).Get());
    for (int n : tracks) {
        Open o;
        if (n < 0 || n >= (int)first.size()) die("no such video track");
        bool ok = false, big = large(first[n].w, first[n].h);
        for (size_t card : ways(big)) {
            ComPtr<IMFSourceReader> r = openReader(path, true, card);
            if (!r) continue;
            std::vector<Track> ts = videoTracks(r.Get());
            if (n >= (int)ts.size()) continue;
            Open t; t.r = r; t.k = ts[n];
            if (!selectOutput(r.Get(), t.k, w, h, gray, &t.w, &t.h)) continue;
            o = t; ok = true;
            bool hardware = false;
            std::string decoder = decoderName(r.Get(), t.k.stream, &hardware);
            fprintf(stderr, "track %d: %s, %s%s\n", n, card ? cardNames[card - 1].c_str() : "no graphics card device",
                    decoder.empty() ? "decoder not told" : decoder.c_str(), hardware ? " (of a graphics card)" : "");
            break;
        }
        if (!ok) die(big ? "this video is larger than the decoders of this computer can read" : "this video format cannot be decoded on this computer");
        open.push_back(o);
    }
    if (argc == 6) {
        for (size_t i = 0; i < open.size(); i++) {
            Open &o = open[i];
            for (long k = 0;; k++) {
                DWORD flags = 0; LONGLONG ts = 0; ComPtr<IMFSample> s;
                HRESULT hr = o.r->ReadSample(o.k.stream, 0, NULL, &flags, &ts, &s);
                if (FAILED(hr)) die("decoding stopped", hr);
                if (flags & MF_SOURCE_READERF_ENDOFSTREAM) break;
                if (flags & MF_SOURCE_READERF_CURRENTMEDIATYPECHANGED) {
                    ComPtr<IMFMediaType> cur;
                    if (SUCCEEDED(o.r->GetCurrentMediaType(o.k.stream, &cur))) MFGetAttributeSize(cur.Get(), MF_MT_FRAME_SIZE, &o.w, &o.h);
                }
                if (s && k % every == 0) emit(s.Get(), ts, (uint32_t)tracks[i], o.w, o.h, gray);
            }
        }
        return 0;
    }
    for (double want : times) {
        for (size_t i = 0; i < open.size(); i++) {
            Open &o = open[i];
            double half = o.k.fps > 1 ? 0.45 / o.k.fps : 0.01;
            PROPVARIANT pos;
            PropVariantInit(&pos);
            pos.vt = VT_I8;
            pos.hVal.QuadPart = (LONGLONG)(std::max(0.0, want - half) * 1e7);
            if (FAILED(o.r->SetCurrentPosition(GUID_NULL, pos))) die("cannot move to the wanted time");
            ComPtr<IMFSample> best; LONGLONG bts = 0; double bd = 1e9;
            for (;;) {
                DWORD flags = 0; LONGLONG ts = 0; ComPtr<IMFSample> s;
                HRESULT hr = o.r->ReadSample(o.k.stream, 0, NULL, &flags, &ts, &s);
                if (FAILED(hr)) die("decoding stopped", hr);
                if (flags & MF_SOURCE_READERF_ENDOFSTREAM) break;
                if (!s) continue;
                double d = std::fabs(ts / 1e7 - want);
                if (d < bd) { best = s; bts = ts; bd = d; }
                if (ts / 1e7 >= want + half || (ts / 1e7 >= want && d > bd)) break;
            }
            if (best) emit(best.Get(), bts, (uint32_t)tracks[i], o.w, o.h, gray);
        }
    }
    return 0;
}

static int image(const wchar_t *path) {
    ComPtr<IWICImagingFactory> f;
    HRESULT hr = CoCreateInstance(CLSID_WICImagingFactory, NULL, CLSCTX_INPROC_SERVER, IID_PPV_ARGS(&f));
    if (FAILED(hr)) die("the image reader of Windows is not available", hr);
    ComPtr<IWICBitmapDecoder> dec;
    hr = f->CreateDecoderFromFilename(path, NULL, GENERIC_READ, WICDecodeMetadataCacheOnDemand, &dec);
    if (FAILED(hr)) die("this image cannot be read on this computer", hr);
    ComPtr<IWICBitmapFrameDecode> fr;
    hr = dec->GetFrame(0, &fr);
    if (FAILED(hr)) die("this image cannot be decoded on this computer", hr);
    ComPtr<IWICFormatConverter> cv;
    f->CreateFormatConverter(&cv);
    hr = cv->Initialize(fr.Get(), GUID_WICPixelFormat24bppRGB, WICBitmapDitherTypeNone, NULL, 0.0, WICBitmapPaletteTypeCustom);
    if (FAILED(hr)) die("this image cannot be decoded on this computer", hr);
    UINT w = 0, h = 0;
    cv->GetSize(&w, &h);
    if (!w || !h) die("this image cannot be decoded on this computer");
    header(0, 0, w, h, 3);
    const UINT band = 256;
    std::vector<uint8_t> buf((size_t)w * 3 * band);
    for (UINT y = 0; y < h; y += band) {
        UINT n = std::min(band, h - y);
        WICRect rc = {0, (INT)y, (INT)w, (INT)n};
        hr = cv->CopyPixels(&rc, w * 3, w * 3 * n, buf.data());
        if (FAILED(hr)) die("the picture data of this image cannot be decoded", hr);
        put(buf.data(), (size_t)w * 3 * n);
    }
    return 0;
}

int wmain(int argc, wchar_t **argv) {
    _setmode(_fileno(stdout), _O_BINARY);
    setvbuf(stdout, NULL, _IOFBF, 1 << 20);
    if (FAILED(CoInitializeEx(NULL, COINIT_MULTITHREADED))) die("cannot start");
    std::wstring cmd = argc > 1 ? argv[1] : L"";
    int rc = 2;
    if (cmd == L"image" && argc == 3) rc = image(argv[2]);
    else if (cmd == L"probe" && argc == 3) { if (FAILED(MFStartup(MF_VERSION))) die("the video reader of Windows is not available"); rc = probe(argv[2]); }
    else if (cmd == L"frames") { if (FAILED(MFStartup(MF_VERSION))) die("the video reader of Windows is not available"); rc = frames(argc - 2, argv + 2); }
    else die("usage: hs-media probe|image|frames <file> ...");
    fflush(stdout);
    ExitProcess(rc);
}
