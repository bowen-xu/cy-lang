class Button:
    @interface
    def draw(self) -> int64:
        return 0

class Menu:
    @interface
    def draw(self) -> int64:
        return 0

class LightButton(Button):
    def draw(self) -> int64:
        return 1

class LightMenu(Menu):
    def draw(self) -> int64:
        return 2

class WidgetFactory:
    @interface
    def button(self) -> vref[Button]: ...

    @interface
    def menu(self) -> vref[Menu]: ...

class LightFactory(WidgetFactory):
    button_value: LightButton
    menu_value: LightMenu

    def __init__(self):
        self.button_value = LightButton()
        self.menu_value = LightMenu()

    def button(self) -> vref[Button]:
        return vref[Button](self.button_value)

    def menu(self) -> vref[Menu]:
        return vref[Menu](self.menu_value)

def draw_widgets(factory: vref[WidgetFactory]) -> int64:
    button = factory.button()
    menu = factory.menu()
    return button.draw() * 10 + menu.draw()

def main() -> int64:
    factory = LightFactory()
    return draw_widgets(vref[WidgetFactory](factory))
