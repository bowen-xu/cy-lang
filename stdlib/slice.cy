# Cy standard library slice value type.


class slice:
    """Represent a start/stop/step slice specification."""
    start: int64
    stop: int64
    step: int64
    has_start: bool
    has_stop: bool
    has_step: bool

    @overload
    def __init__(self):
        self.start = 0
        self.stop = 0
        self.step = 1
        self.has_start = False
        self.has_stop = False
        self.has_step = False

    @overload
    def __init__(self, stop: int64):
        self.start = 0
        self.stop = stop
        self.step = 1
        self.has_start = False
        self.has_stop = True
        self.has_step = False

    @overload
    def __init__(self, stop: NoneType):
        self.start = 0
        self.stop = 0
        self.step = 1
        self.has_start = False
        self.has_stop = False
        self.has_step = False

    @overload
    def __init__(self, start: int64, stop: int64):
        self.start = start
        self.stop = stop
        self.step = 1
        self.has_start = True
        self.has_stop = True
        self.has_step = False

    @overload
    def __init__(self, start: NoneType, stop: int64):
        self.start = 0
        self.stop = stop
        self.step = 1
        self.has_start = False
        self.has_stop = True
        self.has_step = False

    @overload
    def __init__(self, start: int64, stop: NoneType):
        self.start = start
        self.stop = 0
        self.step = 1
        self.has_start = True
        self.has_stop = False
        self.has_step = False

    @overload
    def __init__(self, start: NoneType, stop: NoneType):
        self.start = 0
        self.stop = 0
        self.step = 1
        self.has_start = False
        self.has_stop = False
        self.has_step = False

    @overload
    def __init__(self, start: int64, stop: int64, step: int64):
        self.start = start
        self.stop = stop
        self.step = step
        self.has_start = True
        self.has_stop = True
        self.has_step = True

    @overload
    def __init__(self, start: NoneType, stop: int64, step: int64):
        self.start = 0
        self.stop = stop
        self.step = step
        self.has_start = False
        self.has_stop = True
        self.has_step = True

    @overload
    def __init__(self, start: int64, stop: NoneType, step: int64):
        self.start = start
        self.stop = 0
        self.step = step
        self.has_start = True
        self.has_stop = False
        self.has_step = True

    @overload
    def __init__(self, start: int64, stop: int64, step: NoneType):
        self.start = start
        self.stop = stop
        self.step = 1
        self.has_start = True
        self.has_stop = True
        self.has_step = False

    @overload
    def __init__(self, start: NoneType, stop: NoneType, step: int64):
        self.start = 0
        self.stop = 0
        self.step = step
        self.has_start = False
        self.has_stop = False
        self.has_step = True

    @overload
    def __init__(self, start: NoneType, stop: int64, step: NoneType):
        self.start = 0
        self.stop = stop
        self.step = 1
        self.has_start = False
        self.has_stop = True
        self.has_step = False

    @overload
    def __init__(self, start: int64, stop: NoneType, step: NoneType):
        self.start = start
        self.stop = 0
        self.step = 1
        self.has_start = True
        self.has_stop = False
        self.has_step = False

    @overload
    def __init__(self, start: NoneType, stop: NoneType, step: NoneType):
        self.start = 0
        self.stop = 0
        self.step = 1
        self.has_start = False
        self.has_stop = False
        self.has_step = False
