class Renderer:
    @interface
    def draw_circle(self, radius: int64) -> int64:
        return 0

class VectorRenderer(Renderer):
    def draw_circle(self, radius: int64) -> int64:
        return radius * 2

class RasterRenderer(Renderer):
    def draw_circle(self, radius: int64) -> int64:
        return radius * 3

class Circle:
    renderer: vref[Renderer]
    radius: int64

    def __init__(self, renderer: vref[Renderer], radius: int64):
        self.renderer = renderer
        self.radius = radius

    def draw(self) -> int64:
        return self.renderer.draw_circle(self.radius)

def main() -> int64:
    vector = VectorRenderer()
    raster = RasterRenderer()
    first = Circle(vref[Renderer](vector), 4)
    second = Circle(vref[Renderer](raster), 5)
    return first.draw() + second.draw()
