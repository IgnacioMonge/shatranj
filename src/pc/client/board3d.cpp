#include "board3d.h"

#include "piece_renderer.h"

#include <QCoreApplication>
#include <QFile>
#include <QHash>
#include <QJsonArray>
#include <QJsonDocument>
#include <QJsonObject>
#include <QMutex>
#include <QMutexLocker>
#include <QPolygonF>
#include <QThreadPool>

#include <algorithm>
#include <array>
#include <atomic>
#include <cmath>
#include <limits>
#include <memory>

namespace Board3d {
namespace {

constexpr double kCreaseCos = 0.77;    // faces under ~40 degrees apart shade smoothly

struct V {
    double x, y, z;
};

V operator+(V a, V b) { return {a.x + b.x, a.y + b.y, a.z + b.z}; }
V operator-(V a, V b) { return {a.x - b.x, a.y - b.y, a.z - b.z}; }
V operator*(V a, double k) { return {a.x * k, a.y * k, a.z * k}; }
double dot(V a, V b) { return a.x * b.x + a.y * b.y + a.z * b.z; }
double length(V a) { return std::sqrt(dot(a, a)); }
V normalized(V a)
{
    const double l = length(a);
    return l > 0 ? a * (1.0 / l) : a;
}

// Key light from the front left, high; a weak fill from the right.
const V kKey = normalized({-0.45, 0.55, 0.85});
const V kFill = normalized({0.8, 0.2, 0.35});

// --- Meshes ------------------------------------------------------------

struct Mesh {
    std::vector<V> vertices;
    std::vector<std::vector<int>> faces;
    std::vector<double> dim;  // light scale per face, below 1 for the eyes
    std::vector<V> faceNormals;
    std::vector<std::vector<V>> cornerNormals;  // smooth across shallow edges
};

using MeshSet = QHash<char, Mesh>;

void prepare(Mesh &mesh)
{
    std::vector<std::vector<int>> incident(mesh.vertices.size());
    for (size_t f = 0; f < mesh.faces.size(); ++f) {
        const std::vector<int> &ids = mesh.faces[f];
        V n = {0, 0, 0};  // Newell normal, as next_3d_art.normal
        for (size_t i = 0; i < ids.size(); ++i) {
            const V a = mesh.vertices[ids[i]];
            const V b = mesh.vertices[ids[(i + 1) % ids.size()]];
            n = n + V{(a.y - b.y) * (a.z + b.z), (a.z - b.z) * (a.x + b.x),
                      (a.x - b.x) * (a.y + b.y)};
        }
        mesh.faceNormals.push_back(normalized(n));
        for (int id : ids) incident[id].push_back(static_cast<int>(f));
    }
    for (size_t f = 0; f < mesh.faces.size(); ++f) {
        std::vector<V> corners;
        const V own = mesh.faceNormals[f];
        for (int id : mesh.faces[f]) {
            V sum = {0, 0, 0};
            for (int other : incident[id]) {
                if (dot(mesh.faceNormals[other], own) >= kCreaseCos) sum = sum + mesh.faceNormals[other];
            }
            corners.push_back(normalized(sum));
        }
        mesh.cornerNormals.push_back(std::move(corners));
    }
}

std::shared_ptr<MeshSet> loadMeshSet(const QString &set)
{
    if (set.isEmpty()) return nullptr;
    const QString path = PieceRenderer::assetPath(
        QStringLiteral("assets/pc-client/piece_sets/%1/3d.json").arg(set));
    QFile file(path);
    if (path.isEmpty() || !file.open(QIODevice::ReadOnly)) return nullptr;
    const QJsonObject pieces =
        QJsonDocument::fromJson(file.readAll()).object().value(QStringLiteral("pieces")).toObject();
    auto meshes = std::make_shared<MeshSet>();
    for (const char kind : QByteArray("PNBRQK")) {
        const QJsonObject o = pieces.value(QString(QChar(kind))).toObject();
        Mesh mesh;
        for (const QJsonValue &v : o.value(QStringLiteral("vertices")).toArray()) {
            const QJsonArray a = v.toArray();
            mesh.vertices.push_back({a.at(0).toDouble(), a.at(1).toDouble(), a.at(2).toDouble()});
        }
        for (const QJsonValue &f : o.value(QStringLiteral("faces")).toArray()) {
            std::vector<int> ids;
            for (const QJsonValue &i : f.toArray()) {
                const int id = i.toInt(-1);
                if (id < 0 || id >= static_cast<int>(mesh.vertices.size())) return nullptr;
                ids.push_back(id);
            }
            if (ids.size() < 3) return nullptr;
            mesh.faces.push_back(std::move(ids));
        }
        if (mesh.faces.empty()) return nullptr;
        mesh.dim.assign(mesh.faces.size(), 1.0);
        for (const QJsonValue &d : o.value(QStringLiteral("dim")).toArray()) {
            const QJsonArray a = d.toArray();
            const int face = a.at(0).toInt(-1);
            if (face < 0 || face >= static_cast<int>(mesh.faces.size())) return nullptr;
            mesh.dim[face] = a.at(1).toDouble();
        }
        prepare(mesh);
        meshes->insert(kind, std::move(mesh));
    }
    return meshes;
}

// The current set's meshes; a set without them borrows CALIF's.
std::shared_ptr<MeshSet> currentMeshes()
{
    static QHash<QString, std::shared_ptr<MeshSet>> sets;
    for (const QString &name : {PieceRenderer::pieceSet(), QStringLiteral("california")}) {
        if (!sets.contains(name)) sets.insert(name, loadMeshSet(name));
        if (const auto meshes = sets.value(name)) return meshes;
    }
    return nullptr;
}

// --- Shading -----------------------------------------------------------

struct Material {
    V albedo;  // linear
    double specular, shininess, rim;
};

double linear(double srgb) { return std::pow(srgb, 2.2); }

const Material kIvory = {{linear(0.94), linear(0.90), linear(0.79)}, 0.30, 36, 0.12};
const Material kEbony = {{linear(0.12), linear(0.11), linear(0.10)}, 0.45, 90, 0.07};

// sRGB bytes of linear values 0..1, in 1/4096 steps: pow per channel and
// pixel was most of the shading time.
int toSrgb(double linear)
{
    static const std::array<std::uint8_t, 4097> table = [] {
        std::array<std::uint8_t, 4097> t{};
        for (size_t i = 0; i < t.size(); ++i) {
            t[i] = static_cast<std::uint8_t>(qRound(std::pow(i / 4096.0, 1 / 2.2) * 255));
        }
        return t;
    }();
    return table[static_cast<size_t>(std::clamp(linear, 0.0, 1.0) * 4096 + 0.5)];
}

QRgb shade(const Material &m, V n, V toEye, double height, double dim)
{
    n = normalized(n);
    const double diffuse = std::max(0.0, dot(n, kKey));
    const double fill = std::max(0.0, dot(n, kFill));
    const double sky = 0.5 + 0.5 * n.z;
    // Darker towards the foot, where the piece meets the board.
    const double t = std::clamp(height / 0.22, 0.0, 1.0);
    const double occlusion = 0.55 + 0.45 * t * t * (3 - 2 * t);
    const double light = (0.10 + 0.16 * sky + 0.95 * diffuse + 0.22 * fill) * occlusion * dim;
    const double spec = diffuse > 0 && dim == 1
        ? m.specular * std::pow(std::max(0.0, dot(n, normalized(kKey + toEye))), m.shininess) : 0.0;
    const double edge = 1 - std::clamp(dot(n, toEye), 0.0, 1.0);
    const double rim = m.rim * edge * edge * edge;
    return qRgb(toSrgb(m.albedo.x * light + spec + rim), toSrgb(m.albedo.y * light + spec + rim),
                toSrgb(m.albedo.z * light + spec + rim));
}

// --- Rasterising -------------------------------------------------------

struct ScreenVertex {
    double x, y, depth;
};

struct RenderPoolState {
    QMutex mutex;
    QThreadPool *pool = nullptr;
    bool shutdown = false;
};

RenderPoolState &renderPoolState()
{
    static RenderPoolState state;
    return state;
}

void destroyRenderPool()
{
    RenderPoolState &state = renderPoolState();
    QThreadPool *toDelete = nullptr;
    {
        QMutexLocker locker(&state.mutex);
        state.shutdown = true;
        toDelete = state.pool;
        state.pool = nullptr;
    }
    if (toDelete != nullptr) {
        toDelete->waitForDone();
        delete toDelete;
    }
}

QThreadPool *sharedRenderPool()
{
    if (QCoreApplication::instance() == nullptr) return nullptr;
    RenderPoolState &state = renderPoolState();
    QMutexLocker locker(&state.mutex);
    if (state.shutdown) return nullptr;
    if (state.pool == nullptr) {
        state.pool = new QThreadPool;
        qAddPostRoutine(destroyRenderPool);
    }
    return state.pool;
}

// Runs job(0) .. job(count - 1) on every core. The threads are kept: starting
// new ones for each of a frame's passes cost more than the work.
template <typename Job>
void parallel(int count, Job job)
{
    if (count <= 0) return;
    QThreadPool *const pool = count > 1 ? sharedRenderPool() : nullptr;
    const int helpers = pool ? std::min(count, pool->maxThreadCount()) - 1 : 0;
    if (helpers <= 0) {
        for (int i = 0; i < count; ++i) job(i);
        return;
    }
    std::atomic<int> next{0};
    const auto run = [&]() {
        for (int i = next.fetch_add(1, std::memory_order_relaxed); i < count;
             i = next.fetch_add(1, std::memory_order_relaxed)) {
            job(i);
        }
    };
    for (int t = 0; t < helpers; ++t) {
        pool->start(run);
    }
    run();
    pool->waitForDone();
}

// Rows a triangle may touch, clamped to [0, height).
std::pair<int, int> rowSpan(const ScreenVertex &a, const ScreenVertex &b, const ScreenVertex &c,
                            int height)
{
    return {std::max(0, static_cast<int>(std::floor(std::min({a.y, b.y, c.y})))),
            std::min(height - 1, static_cast<int>(std::ceil(std::max({a.y, b.y, c.y}))))};
}

// Calls plot(x, y, wa, wb) for each pixel centre inside the triangle, in rows
// [rowBegin, rowEnd); the third weight is 1 - wa - wb.
template <typename Plot>
void triangle(const ScreenVertex &a, const ScreenVertex &b, const ScreenVertex &c,
              int width, int rowBegin, int rowEnd, Plot plot)
{
    const double area = (b.x - a.x) * (c.y - a.y) - (b.y - a.y) * (c.x - a.x);
    if (std::abs(area) < 1e-9) return;
    const int x0 = std::max(0, static_cast<int>(std::floor(std::min({a.x, b.x, c.x}))));
    const int x1 = std::min(width - 1, static_cast<int>(std::ceil(std::max({a.x, b.x, c.x}))));
    const int y0 = std::max(rowBegin, static_cast<int>(std::floor(std::min({a.y, b.y, c.y}))));
    const int y1 = std::min(rowEnd - 1, static_cast<int>(std::ceil(std::max({a.y, b.y, c.y}))));
    // Barycentric weights are linear in the pixel position: step them.
    const double inv = 1 / area;
    const double ax = (b.y - c.y) * inv, ay = (c.x - b.x) * inv;
    const double ak = (b.x * c.y - b.y * c.x) * inv;
    const double bx = (c.y - a.y) * inv, by = (a.x - c.x) * inv;
    const double bk = (c.x * a.y - c.y * a.x) * inv;
    for (int y = y0; y <= y1; ++y) {
        const double py = y + 0.5;
        double wa = ak + ay * py + ax * (x0 + 0.5);
        double wb = bk + by * py + bx * (x0 + 0.5);
        for (int x = x0; x <= x1; ++x, wa += ax, wb += bx) {
            if (wa >= 0 && wb >= 0 && wa + wb <= 1) plot(x, y, wa, wb);
        }
    }
}

void boxBlur(std::vector<float> &values, int width, int height, int radius)
{
    if (width <= 0 || height <= 0 || radius <= 0 ||
        values.size() < static_cast<size_t>(width) * height) {
        return;
    }
    std::vector<float> tmp(values.size());
    const float scale = 1.0f / (2 * radius + 1);
    const auto row = [width](std::vector<float> &v, int y) {
        return v.data() + static_cast<size_t>(y) * width;
    };
    constexpr int kColumns = 64;  // the vertical pass walks rows of a column strip
    for (int pass = 0; pass < 2; ++pass) {
        parallel(height, [&](int y) {
            const float *in = row(values, y);
            float *out = row(tmp, y);
            float sum = 0;
            for (int x = -radius; x <= radius; ++x) sum += in[std::clamp(x, 0, width - 1)];
            for (int x = 0; x < width; ++x) {
                out[x] = sum * scale;
                sum += in[std::min(x + radius + 1, width - 1)] - in[std::max(x - radius, 0)];
            }
        });
        parallel((width + kColumns - 1) / kColumns, [&](int strip) {
            const int x0 = strip * kColumns;
            const int count = std::min(kColumns, width - x0);
            float sum[kColumns] = {};
            for (int y = -radius; y <= radius; ++y) {
                const float *in = row(tmp, std::clamp(y, 0, height - 1)) + x0;
                for (int i = 0; i < count; ++i) sum[i] += in[i];
            }
            for (int y = 0; y < height; ++y) {
                float *out = row(values, y) + x0;
                const float *add = row(tmp, std::min(y + radius + 1, height - 1)) + x0;
                const float *drop = row(tmp, std::max(y - radius, 0)) + x0;
                for (int i = 0; i < count; ++i) {
                    out[i] = sum[i] * scale;
                    sum[i] += add[i] - drop[i];
                }
            }
        });
    }
}

// One piece placed for this frame: its mesh's vertices on the board and on
// screen, and its shadow cast onto the floor.
struct Placed {
    const Mesh *mesh = nullptr;
    double mirror = 1;  // black pieces are mirrored, so the knights face each other
    const Material *material = nullptr;
    std::uint8_t id = 0;
    std::vector<V> world;
    std::vector<ScreenVertex> screen;
    std::vector<ScreenVertex> cast;
    std::vector<std::array<int, 2>> front;   // face, fan corner of each visible triangle
    std::vector<std::array<int, 3>> shadows; // vertices of each light-facing triangle
};

// A triangle of a placed piece: piece, face and fan corner (or vertex) index.
struct TriangleRef {
    int piece;
    int item;
};

// Triangles in buckets of kBandRows rows, so each core rasterises its own rows.
constexpr int kBandRows = 8;

template <typename Corners>
std::vector<std::vector<TriangleRef>> bucket(const std::vector<Placed> &placed, int height,
                                             bool shadows, Corners corners)
{
    std::vector<std::vector<TriangleRef>> bands((height + kBandRows - 1) / kBandRows);
    for (int p = 0; p < static_cast<int>(placed.size()); ++p) {
        const int count = static_cast<int>(shadows ? placed[p].shadows.size() : placed[p].front.size());
        for (int i = 0; i < count; ++i) {
            const auto v = corners(placed[p], i);
            const auto [y0, y1] = rowSpan(*v[0], *v[1], *v[2], height);
            for (int band = y0 / kBandRows; y0 <= y1 && band <= y1 / kBandRows; ++band) {
                bands[band].push_back({p, i});
            }
        }
    }
    return bands;
}

} // namespace

// --- Camera ------------------------------------------------------------

Camera Camera::clamped() const
{
    Camera c = *this;
    c.azimuth = std::remainder(c.azimuth, 360.0);
    c.elevation = std::clamp(c.elevation, 15.0, 85.0);
    c.zoom = std::clamp(c.zoom, 0.6, 1.8);
    return c;
}

View View::aimed(const Camera &camera)
{
    View view;
    // Home: behind the near edge, 44 degrees up and far enough back that the
    // near pieces show their sides, not just their tops.
    constexpr double kDistance = 17;
    constexpr double kDegree = 3.14159265358979 / 180;
    const Camera c = camera.clamped();
    const double distance = kDistance;
    const double elevation = c.elevation * kDegree;
    const double azimuth = c.azimuth * kDegree;
    const V target = {4, 4, 0.3};
    const V eye = target + V{distance * std::cos(elevation) * std::sin(azimuth),
                             distance * std::cos(elevation) * std::cos(azimuth),
                             distance * std::sin(elevation)};
    const V forward = normalized(target - eye);
    const V right = normalized({-forward.y, forward.x, 0});
    const V up = {forward.y * right.z - forward.z * right.y, forward.z * right.x - forward.x * right.z,
                  forward.x * right.y - forward.y * right.x};
    const auto store = [](double *to, V v) { to[0] = v.x; to[1] = v.y; to[2] = v.z; };
    store(view.eye_, eye);
    store(view.right_, right);
    store(view.up_, up);
    store(view.forward_, forward);
    return view;
}

View View::fitted(const QSizeF &size, const Camera &camera)
{
    // Fit the frame and the tallest pieces on every edge into the widget from
    // where the camera stands; the zoom then scales around the board's centre.
    Camera standing = camera.clamped();
    const double zoom = standing.zoom;
    standing.zoom = 1;
    View view = aimed(standing);
    const double e = kFrame;
    const double d = kFrameDepth;
    const double extent[][3] = {
        {-e, -e, 0}, {8 + e, -e, 0}, {-e, 8 + e, 0}, {8 + e, 8 + e, 0},
        {-e, -e, -d}, {8 + e, -e, -d}, {-e, 8 + e, -d}, {8 + e, 8 + e, -d},
        {0.2, 0.2, 1.6}, {7.8, 0.2, 1.6}, {0.2, 7.8, 1.6}, {7.8, 7.8, 1.6},
    };
    double x0 = 1e9, y0 = 1e9, x1 = -1e9, y1 = -1e9;
    for (const auto &p : extent) {
        const QPointF q = view.project(p[0], p[1], p[2]);
        x0 = std::min(x0, q.x());
        x1 = std::max(x1, q.x());
        y0 = std::min(y0, q.y());
        y1 = std::max(y1, q.y());
    }
    constexpr double kSide = 6, kTop = 6, kBottom = 6;
    const double scale = std::min((size.width() - 2 * kSide) / (x1 - x0),
                                  (size.height() - kTop - kBottom) / (y1 - y0));
    view.scale_ = scale;
    view.offset_ = QPointF(size.width() / 2 - scale * (x0 + x1) / 2,
                           kTop + (size.height() - kTop - kBottom) / 2 - scale * (y0 + y1) / 2);
    // The camera looks at the board's centre, which projects onto offset_:
    // scaling about it zooms without moving the centre.
    view.scale_ *= zoom;
    return view;
}

double View::toCamera(double x, double y, double z, double &cx, double &cy) const
{
    const double d[3] = {x - eye_[0], y - eye_[1], z - eye_[2]};
    cx = d[0] * right_[0] + d[1] * right_[1] + d[2] * right_[2];
    cy = d[0] * up_[0] + d[1] * up_[1] + d[2] * up_[2];
    return d[0] * forward_[0] + d[1] * forward_[1] + d[2] * forward_[2];
}

QPointF View::project(double x, double y, double z) const
{
    double cx = 0;
    double cy = 0;
    const double depth = toCamera(x, y, z, cx, cy);
    return offset_ + QPointF(cx / depth, -cy / depth) * scale_;
}

QTransform View::floor() const
{
    QPolygonF square;
    square << QPointF(0, 0) << QPointF(8, 0) << QPointF(8, 8) << QPointF(0, 8);
    QPolygonF floor;
    floor << project(0, 0) << project(8, 0) << project(8, 8) << project(0, 8);
    QTransform transform;
    QTransform::quadToQuad(square, floor, transform);
    return transform;
}

int Layer::squareAt(const QPointF &pos) const
{
    const int x = static_cast<int>(pos.x() * pixelsPerLogical);
    const int y = static_cast<int>(pos.y() * pixelsPerLogical);
    if (x < 0 || y < 0 || x >= width || y >= height) return -1;
    return static_cast<int>(ids[static_cast<size_t>(y) * width + x]) - 1;
}

// --- Floor -------------------------------------------------------------

QImage floorImage(const View &view, const QImage &flat, const QSizeF &size,
                  double devicePixelRatio)
{
    if (size.width() <= 0 || size.height() <= 0 || devicePixelRatio <= 0) {
        return {};
    }
    const int w = static_cast<int>(std::ceil(size.width() * devicePixelRatio));
    const int h = static_cast<int>(std::ceil(size.height() * devicePixelRatio));
    if (w <= 0 || h <= 0) {
        return {};
    }
    QImage out(w, h, QImage::Format_ARGB32_Premultiplied);
    bool invertible = false;
    const QTransform toBoard =
        (view.floor() * QTransform::fromScale(devicePixelRatio, devicePixelRatio))
            .inverted(&invertible);
    const QImage source = flat.convertToFormat(QImage::Format_ARGB32_Premultiplied);
    if (!invertible || source.isNull()) {
        out.fill(Qt::transparent);
        return out;
    }
    uchar *const pixels = out.bits();
    const qsizetype stride = out.bytesPerLine();
    const int sw = source.width();
    const int sh = source.height();
    const double unitX = sw / 8.0;
    const double unitY = sh / 8.0;
    // Each device pixel looks up its point on the board and samples the flat
    // image there, bilinearly: QPainter's perspective path was the slow part.
    parallel(h, [&](int y) {
        auto *line = reinterpret_cast<QRgb *>(pixels + y * stride);
        const double py = y + 0.5;
        for (int x = 0; x < w; ++x) {
            const double px = x + 0.5;
            const double q = toBoard.m13() * px + toBoard.m23() * py + toBoard.m33();
            const double u = (toBoard.m11() * px + toBoard.m21() * py + toBoard.m31()) / q;
            const double v = (toBoard.m12() * px + toBoard.m22() * py + toBoard.m32()) / q;
            if (u < 0 || v < 0 || u >= 8 || v >= 8) {
                line[x] = 0;
                continue;
            }
            const double sx = std::clamp(u * unitX - 0.5, 0.0, sw - 1.0);
            const double sy = std::clamp(v * unitY - 0.5, 0.0, sh - 1.0);
            const int x0 = static_cast<int>(sx);
            const int y0 = static_cast<int>(sy);
            const int x1 = std::min(x0 + 1, sw - 1);
            const int y1 = std::min(y0 + 1, sh - 1);
            const auto *top = reinterpret_cast<const QRgb *>(source.constScanLine(y0));
            const auto *bottom = reinterpret_cast<const QRgb *>(source.constScanLine(y1));
            const int fx = static_cast<int>((sx - x0) * 256);
            const int fy = static_cast<int>((sy - y0) * 256);
            // Light falls from the front: the back row is about a quarter darker.
            const int light = static_cast<int>((1 - 0.27 * (1 - v / 8)) * 256);
            QRgb result = 0;
            for (int shift = 0; shift < 32; shift += 8) {
                const auto at = [shift](QRgb c) { return static_cast<int>((c >> shift) & 0xff); };
                const int upper = at(top[x0]) * (256 - fx) + at(top[x1]) * fx;
                const int lower = at(bottom[x0]) * (256 - fx) + at(bottom[x1]) * fx;
                int value = (upper * (256 - fy) + lower * fy) >> 16;
                if (shift < 24) value = (value * light) >> 8;
                result |= static_cast<QRgb>(value) << shift;
            }
            line[x] = result;
        }
    });
    out.setDevicePixelRatio(devicePixelRatio);
    return out;
}

// --- Pieces ------------------------------------------------------------

Layer render(const View &view, const QSizeF &size, double devicePixelRatio,
             const QVector<Piece> &pieces, double supersample)
{
    Layer layer;
    if (size.width() <= 0 || size.height() <= 0 ||
        devicePixelRatio <= 0 || supersample <= 0) {
        return layer;
    }
    const std::shared_ptr<MeshSet> meshes = currentMeshes();
    if (!meshes) return layer;
    const int outW = static_cast<int>(std::ceil(size.width() * devicePixelRatio));
    const int outH = static_cast<int>(std::ceil(size.height() * devicePixelRatio));
    if (outW <= 0 || outH <= 0) return layer;
    const double px = devicePixelRatio * supersample;
    const int w = supersample == 2 ? outW * 2 : static_cast<int>(std::ceil(size.width() * px));
    const int h = supersample == 2 ? outH * 2 : static_cast<int>(std::ceil(size.height() * px));
    if (w <= 0 || h <= 0) return layer;
    layer.width = w;
    layer.height = h;
    layer.pixelsPerLogical = px;
    layer.ids.assign(static_cast<size_t>(w) * h, 0);
    // Shadows are blurred anyway: half the layer's resolution is enough.
    const double sp = px >= 1 ? px / 2 : px;
    const int sw = std::max(1, static_cast<int>(std::ceil(size.width() * sp)));
    const int sh = std::max(1, static_cast<int>(std::ceil(size.height() * sp)));

    const V eye = {view.eye()[0], view.eye()[1], view.eye()[2]};
    std::vector<Placed> placed;
    for (const Piece &piece : pieces) {
        const char kind = static_cast<char>(piece.piece >= 'a' ? piece.piece - 'a' + 'A' : piece.piece);
        const auto it = meshes->constFind(kind);
        if (it == meshes->constEnd()) continue;
        Placed p;
        p.mesh = &it.value();
        p.mirror = piece.piece >= 'a' ? -1 : 1;
        p.material = piece.piece >= 'a' ? &kEbony : &kIvory;
        p.id = static_cast<std::uint8_t>(1 + piece.row * 8 + piece.col);
        p.world.push_back({piece.col + 0.5, piece.row + 0.5, 0});  // origin, until placed
        placed.push_back(std::move(p));
    }
    const auto flip = [](const Placed &p, V n) { return V{n.x * p.mirror, n.y, n.z}; };
    parallel(static_cast<int>(placed.size()), [&](int index) {
        Placed &p = placed[index];
        const Mesh &mesh = *p.mesh;
        const V origin = p.world.front();
        const size_t count = mesh.vertices.size();
        p.world.resize(count);
        p.screen.resize(count);
        p.cast.resize(count);
        for (size_t i = 0; i < count; ++i) {
            const V m = mesh.vertices[i];
            const V w = origin + V{m.x * p.mirror, m.y, m.z};
            p.world[i] = w;
            const QPointF s = view.project(w.x, w.y, w.z) * px;
            p.screen[i] = {s.x(), s.y(), length(w - eye)};
            const V onFloor = w - kKey * (w.z / kKey.z);
            const QPointF f = view.project(onFloor.x, onFloor.y, onFloor.z) * sp;
            p.cast[i] = {f.x(), f.y(), 0};
        }
        for (size_t f = 0; f < mesh.faces.size(); ++f) {
            const std::vector<int> &ids = mesh.faces[f];
            const V faceNormal = flip(p, mesh.faceNormals[f]);
            // The lit side of a closed mesh casts its whole shadow.
            if (dot(faceNormal, kKey) > 0) {
                for (size_t i = 1; i + 1 < ids.size(); ++i) {
                    p.shadows.push_back({ids[0], ids[i], ids[i + 1]});
                }
            }
            if (dot(faceNormal, eye - p.world[ids[0]]) <= 0) continue;
            for (size_t i = 1; i + 1 < ids.size(); ++i) {
                p.front.push_back({static_cast<int>(f), static_cast<int>(i)});
            }
        }
    });
    // Corners of a visible triangle: the face's first corner and the fan pair.
    const auto frontCorners = [](const Placed &, const std::array<int, 2> &t) {
        return std::array<size_t, 3>{0, static_cast<size_t>(t[1]), static_cast<size_t>(t[1] + 1)};
    };

    // Shadow coverage, softened.
    std::vector<float> shadow(static_cast<size_t>(sw) * sh, 0);
    const auto shadowBands = bucket(placed, sh, true, [](const Placed &p, int i) {
        const std::array<int, 3> &t = p.shadows[i];
        return std::array<const ScreenVertex *, 3>{&p.cast[t[0]], &p.cast[t[1]], &p.cast[t[2]]};
    });
    parallel(static_cast<int>(shadowBands.size()), [&](int band) {
        const int r0 = band * kBandRows;
        const int r1 = std::min(sh, r0 + kBandRows);
        for (const TriangleRef &ref : shadowBands[band]) {
            const Placed &p = placed[ref.piece];
            const std::array<int, 3> &t = p.shadows[ref.item];
            triangle(p.cast[t[0]], p.cast[t[1]], p.cast[t[2]], sw, r0, r1,
                     [&](int x, int y, double, double) {
                         shadow[static_cast<size_t>(y) * sw + x] = 1;
                     });
        }
    });
    boxBlur(shadow, sw, sh, std::max(1, static_cast<int>(3 * sp)));

    // Pieces: depth test first, then shade each visible pixel once, over the
    // shadows sampled from their smaller buffer.
    // Lines are reached through bits(): scanLine() may detach, which threads must not race on.
    QImage image(w, h, QImage::Format_ARGB32_Premultiplied);
    uchar *const pixels = image.bits();
    const qsizetype stride = image.bytesPerLine();
    const auto pieceBands = bucket(placed, h, false, [&](const Placed &p, int i) {
        const std::vector<int> &ids = p.mesh->faces[p.front[i][0]];
        const auto c = frontCorners(p, p.front[i]);
        return std::array<const ScreenVertex *, 3>{&p.screen[ids[c[0]]], &p.screen[ids[c[1]]],
                                                   &p.screen[ids[c[2]]]};
    });
    parallel(static_cast<int>(pieceBands.size()), [&](int band) {
        const int r0 = band * kBandRows;
        const int r1 = std::min(h, r0 + kBandRows);
        const size_t first = static_cast<size_t>(r0) * w;
        const size_t count = static_cast<size_t>(r1 - r0) * w;
        std::vector<float> depth(count, std::numeric_limits<float>::infinity());
        std::vector<int> owner(count, -1);  // index into this band's list
        std::vector<float> weightA(count), weightB(count);
        const std::vector<TriangleRef> &refs = pieceBands[band];
        for (int r = 0; r < static_cast<int>(refs.size()); ++r) {
            const Placed &p = placed[refs[r].piece];
            const std::vector<int> &ids = p.mesh->faces[p.front[refs[r].item][0]];
            const auto c = frontCorners(p, p.front[refs[r].item]);
            const ScreenVertex &a = p.screen[ids[c[0]]];
            const ScreenVertex &b = p.screen[ids[c[1]]];
            const ScreenVertex &d = p.screen[ids[c[2]]];
            triangle(a, b, d, w, r0, r1, [&](int x, int y, double wa, double wb) {
                const size_t at = static_cast<size_t>(y) * w + x - first;
                const float z = static_cast<float>(wa * a.depth + wb * b.depth +
                                                   (1 - wa - wb) * d.depth);
                if (z >= depth[at]) return;
                depth[at] = z;
                owner[at] = r;
                weightA[at] = static_cast<float>(wa);
                weightB[at] = static_cast<float>(wb);
            });
        }
        const double toShadow = sp / px;
        for (int y = r0; y < r1; ++y) {
            auto *line = reinterpret_cast<QRgb *>(pixels + y * stride);
            const double sy = std::clamp((y + 0.5) * toShadow - 0.5, 0.0, sh - 1.0);
            const int sy0 = static_cast<int>(sy);
            const int sy1 = std::min(sy0 + 1, sh - 1);
            const float fy = static_cast<float>(sy - sy0);
            for (int x = 0; x < w; ++x) {
                const size_t at = static_cast<size_t>(y) * w + x - first;
                if (owner[at] < 0) {
                    const double sx = std::clamp((x + 0.5) * toShadow - 0.5, 0.0, sw - 1.0);
                    const int sx0 = static_cast<int>(sx);
                    const int sx1 = std::min(sx0 + 1, sw - 1);
                    const float fx = static_cast<float>(sx - sx0);
                    const auto value = [&](int row, int col) {
                        return shadow[static_cast<size_t>(row) * sw + col];
                    };
                    const float top = value(sy0, sx0) + (value(sy0, sx1) - value(sy0, sx0)) * fx;
                    const float bottom = value(sy1, sx0) + (value(sy1, sx1) - value(sy1, sx0)) * fx;
                    line[x] = qRgba(0, 0, 0, qRound((top + (bottom - top) * fy) * 0.42f * 255));
                    continue;
                }
                const TriangleRef &ref = refs[owner[at]];
                const Placed &p = placed[ref.piece];
                const int face = p.front[ref.item][0];
                const std::vector<int> &ids = p.mesh->faces[face];
                const std::vector<V> &corners = p.mesh->cornerNormals[face];
                const auto c = frontCorners(p, p.front[ref.item]);
                const double wa = weightA[at];
                const double wb = weightB[at];
                const double wc = 1 - wa - wb;
                const V point = p.world[ids[c[0]]] * wa + p.world[ids[c[1]]] * wb +
                                p.world[ids[c[2]]] * wc;
                V normal = flip(p, corners[c[0]] * wa + corners[c[1]] * wb + corners[c[2]] * wc);
                const V toEye = normalized(eye - point);
                if (dot(normal, toEye) < 0) normal = flip(p, p.mesh->faceNormals[face]);
                line[x] = shade(*p.material, normal, toEye, point.z, p.mesh->dim[face]);
                layer.ids[static_cast<size_t>(y) * w + x] = p.id;
            }
        }
    });

    if (w == outW && h == outH) {
        layer.image = image;
    } else if (w == 2 * outW && h == 2 * outH) {
        // Twice the size: average each 2x2 block, the plain supersampling filter.
        layer.image = QImage(outW, outH, QImage::Format_ARGB32_Premultiplied);
        uchar *const target = layer.image.bits();
        const qsizetype targetStride = layer.image.bytesPerLine();
        parallel(outH, [&](int y) {
            const auto *a = reinterpret_cast<const QRgb *>(pixels + 2 * y * stride);
            const auto *b = reinterpret_cast<const QRgb *>(pixels + (2 * y + 1) * stride);
            auto *out = reinterpret_cast<QRgb *>(target + y * targetStride);
            for (int x = 0; x < outW; ++x) {
                const QRgb q[4] = {a[2 * x], a[2 * x + 1], b[2 * x], b[2 * x + 1]};
                const auto mean = [&](int shift) {
                    int sum = 2;
                    for (QRgb c : q) sum += (c >> shift) & 0xff;
                    return static_cast<QRgb>(sum / 4) << shift;
                };
                out[x] = mean(24) | mean(16) | mean(8) | mean(0);
            }
        });
    } else {
        layer.image = image.scaled(outW, outH, Qt::IgnoreAspectRatio, Qt::SmoothTransformation);
    }
    layer.image.setDevicePixelRatio(devicePixelRatio);
    return layer;
}

} // namespace Board3d
