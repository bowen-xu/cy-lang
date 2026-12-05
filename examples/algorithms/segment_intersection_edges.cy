from segment_intersection import Point, intersects

def main() -> int64:
    a = Point(0, 0)
    b = Point(4, 0)
    overlap_start = Point(2, 0)
    overlap_end = Point(6, 0)
    touch = Point(4, 0)
    touch_end = Point(4, 3)
    separate_start = Point(5, 0)
    separate_end = Point(7, 0)
    if intersects(a, b, overlap_start, overlap_end) and intersects(a, b, touch, touch_end) and not intersects(a, b, separate_start, separate_end):
        return 1
    return 0
