import math

import pytest

from desktop_pilot.geometry import ImageMapping, Rect, bounding_rect, fit_size


def test_identity_mapping_with_offset():
    m = ImageMapping(Rect(-2560, -200, 2560, 1440), 2560, 1440)
    assert m.image_to_screen(0, 0) == (-2560, -200)
    assert m.image_to_screen(2559, 1439) == (-1, 1239)
    assert m.screen_to_image(-2560, -200) == (0, 0)
    assert m.scale_x == 1.0


def test_downscaled_mapping_hits_pixel_centres():
    # 3840x2160 monitor captured into a 1430x804 image (the real default on a 4K screen)
    m = ImageMapping(Rect(0, 0, 3840, 2160), 1430, 804)
    sx = 3840 / 1430
    for ix in (0, 1, 10, 715, 1429):
        x, _ = m.image_to_screen(ix, 0)
        assert x == math.floor((ix + 0.5) * sx)
        # the screen pixel maps back into the same image pixel
        assert m.screen_to_image(x, 0)[0] == ix
    # last pixel stays inside the region
    assert m.image_to_screen(1429, 803) == (3838, 2158)


def test_round_trip_every_image_pixel_negative_origin():
    region = Rect(-1920, -1080, 1920, 1080)
    m = ImageMapping(region, 997, 561)  # awkward ratio
    for ix in range(0, 997, 7):
        for iy in range(0, 561, 11):
            x, y = m.image_to_screen(ix, iy)
            assert region.contains(x, y)
            assert m.screen_to_image(x, y) == (ix, iy)


def test_upscaled_mapping_zoom():
    m = ImageMapping(Rect(100, 200, 50, 25), 200, 100)  # 4x zoom
    assert m.image_to_screen(0, 0) == (100, 200)
    assert m.image_to_screen(3, 3) == (100, 200)  # four image pixels per screen pixel
    assert m.image_to_screen(4, 4) == (101, 201)
    assert m.image_to_screen(199, 99) == (149, 224)


def test_out_of_image_raises():
    m = ImageMapping(Rect(0, 0, 100, 100), 50, 50)
    for p in ((-1, 0), (50, 0), (0, 50), (50.2, 3)):
        with pytest.raises(ValueError):
            m.image_to_screen(*p)
    assert m.screen_to_image(100, 0) is None


def test_fractional_image_coordinates():
    m = ImageMapping(Rect(0, 0, 1000, 1000), 100, 100)
    assert m.image_to_screen(10.0, 10.0) == (105, 105)
    assert m.image_to_screen(10.9, 0) == (114, 5)


def test_rect_mappings_cover_area():
    m = ImageMapping(Rect(0, 0, 3840, 2160), 1430, 804)
    r = Rect(1000, 500, 300, 40)
    ir = m.rect_to_image(r)
    back = m.image_rect_to_screen(ir)
    assert back.contains_rect(r)
    assert m.rect_to_image(Rect(5000, 5000, 10, 10)) is None


def test_fit_size_limits():
    assert fit_size(3840, 2160, max_width=1568, max_height=1568, max_pixels=1_150_000) == (1430, 804)
    assert fit_size(800, 600, max_width=1568, max_height=1568, max_pixels=1_150_000) == (800, 600)
    w, h = fit_size(5120, 1440, max_width=1568, max_height=1568, max_pixels=1_150_000)
    assert w <= 1568 and h <= 1568 and w * h <= 1_150_000
    assert fit_size(100, 50, scale=4.0, allow_upscale=True, max_width=1024, max_height=1024) == (400, 200)
    assert fit_size(100, 50, scale=4.0, allow_upscale=False) == (100, 50)
    assert fit_size(3840, 2160, scale=0.5) == (1920, 1080)


def test_rect_helpers():
    a, b = Rect(0, 0, 10, 10), Rect(5, 5, 10, 10)
    assert a.intersect(b) == Rect(5, 5, 5, 5)
    assert a.union(b) == Rect(0, 0, 15, 15)
    assert Rect(0, 0, 10, 10).intersect(Rect(10, 0, 5, 5)) is None
    assert bounding_rect([Rect(-2560, -200, 2560, 1440), Rect(0, 0, 1920, 1080)]) == Rect(-2560, -200, 4480, 1440)
    assert Rect.from_ltrb(10, 10, 5, 5).empty
