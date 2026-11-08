// Renders a small SVG through the installed lunasvg and checks its pixels.

#include <lunasvg.h>

#include <cstdint>
#include <cstdio>

static const char svg[] =
    "<svg xmlns='http://www.w3.org/2000/svg' width='8' height='8'>"
    "<rect x='0' y='0' width='4' height='8' fill='#ff0000'/>"
    "<rect x='4' y='0' width='4' height='4' fill='#0000ff'/>"
    "</svg>";

// ARGB32 premultiplied, stored as B, G, R, A bytes.
static int expect(const lunasvg::Bitmap& bitmap, int x, int y, uint32_t argb)
{
    const uint8_t* p = bitmap.data() + y * bitmap.stride() + x * 4;
    const uint32_t got = uint32_t(p[3]) << 24 | uint32_t(p[2]) << 16 | uint32_t(p[1]) << 8 | p[0];
    if (got == argb)
        return 0;
    std::printf("pixel %d,%d: got %08x, want %08x\n", x, y, unsigned(got), unsigned(argb));
    return 1;
}

int main()
{
    const auto document = lunasvg::Document::loadFromData(svg);
    if (!document) {
        std::puts("loadFromData failed");
        return 1;
    }

    const auto bitmap = document->renderToBitmap();
    if (bitmap.isNull() || bitmap.width() != 8 || bitmap.height() != 8) {
        std::puts("renderToBitmap gave no 8x8 bitmap");
        return 1;
    }

    const int failed = expect(bitmap, 1, 1, 0xffff0000)
                     + expect(bitmap, 6, 1, 0xff0000ff)
                     + expect(bitmap, 6, 6, 0x00000000);
    if (failed == 0)
        std::puts("lunasvg: pixels as expected");
    return failed;
}
