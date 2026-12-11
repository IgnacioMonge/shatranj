#ifndef SHATRANJ_BOARD3D_H
#define SHATRANJ_BOARD3D_H

#include <QImage>
#include <QPointF>
#include <QSizeF>
#include <QTransform>
#include <QVector>

#include <cstdint>
#include <vector>

// Software 3D view of the board: a perspective camera fitted to the widget,
// and the selected set's piece meshes (piece_sets/<set>/3d.json, written by
// tools/export_qt_3d_pieces.py) rendered with smooth shading and cast shadows.
// Board units: x along the files in display order, y down the display rows
// (0 at the back), z up; one square = 1.
namespace Board3d {

constexpr double kFrame = 0.34;      // border around the 64 squares
constexpr double kFrameDepth = 0.16; // thickness shown along the near edge

// Where the camera stands around the board's centre.
struct Camera {
    double azimuth = 0;     // degrees; 0 is behind the near edge, positive turns right
    double elevation = 44;  // degrees above the board
    double zoom = 1;        // above 1 moves closer

    bool isHome() const { return azimuth == 0 && elevation == 44 && zoom == 1; }
    // Keeps the camera above the board and outside its frame.
    Camera clamped() const;
};

class View {
public:
    // The whole board, seen from the camera, fills a widget of this size;
    // the zoom then scales it about the board's centre.
    static View fitted(const QSizeF &size, const Camera &camera = Camera());

    QPointF project(double x, double y, double z = 0) const;
    // Maps (0,0)-(8,8) on the floor to widget pixels.
    QTransform floor() const;
    const double *eye() const { return eye_; }

private:
    static View aimed(const Camera &camera);
    double toCamera(double x, double y, double z, double &cx, double &cy) const;

    double eye_[3] = {};
    double right_[3] = {};
    double up_[3] = {};
    double forward_[3] = {};
    double scale_ = 1;
    QPointF offset_;
};

struct Piece {
    int col;
    int row;
    char piece;  // 'K'..'p'
};

struct Layer {
    QImage image;                 // shadows and pieces, widget size at device scale
    std::vector<std::uint8_t> ids; // 1 + display square (row * 8 + col) per pixel, 0 = none
    int width = 0;
    int height = 0;
    double pixelsPerLogical = 1;

    // Display square of the piece drawn at a widget position, or -1.
    int squareAt(const QPointF &pos) const;
};

// The flat 8x8 board image laid on the floor as the camera sees it, the back
// a little darker; transparent off the board. Widget size at device scale.
QImage floorImage(const View &view, const QImage &flat, const QSizeF &size,
                  double devicePixelRatio);

// Renders the pieces of the current piece set; empty when it has no meshes.
// supersample 2 smooths the edges; 1 is four times faster, 0.5 sixteen.
Layer render(const View &view, const QSizeF &size, double devicePixelRatio,
             const QVector<Piece> &pieces, double supersample = 2);

} // namespace Board3d

#endif // SHATRANJ_BOARD3D_H
