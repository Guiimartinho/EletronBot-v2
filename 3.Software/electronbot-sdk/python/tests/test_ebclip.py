"""Clips for the robot's card: what goes in comes out, small, and in time. The firmware's
own tests (2.Firmware/electronbot-zephyr/tests/card) read the same files."""
import io
import os
import subprocess
import sys

import numpy as np
import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
if os.path.dirname(HERE) not in sys.path:
    sys.path.insert(0, os.path.dirname(HERE))

import ebclip  # noqa: E402

Image = pytest.importorskip("PIL.Image")

SIZE = ebclip.SIZE


def plain(color=(0, 0, 0)):
    return np.full((SIZE, SIZE, 3), color, np.uint8)


def with_square(x, y, side=40, color=(255, 0, 0)):
    rgb = plain()
    rgb[y:y + side, x:x + side] = color
    return rgb


def noise(seed):
    return np.random.default_rng(seed).integers(0, 256, (SIZE, SIZE, 3), np.uint8)


def same_colours(a, b):
    """As far as the format keeps them."""
    return np.array_equal(ebclip.to_565(a), ebclip.to_565(b))


# ------------------------------------------------------------------ the format


def test_every_colour_of_the_format_survives():
    every = np.arange(65536, dtype=np.uint16)
    assert np.array_equal(ebclip.to_565(ebclip.from_565(every)), every)
    assert ebclip.from_565(np.array([0xFFFF, 0]))[0].tolist() == [255, 255, 255]
    near = noise(0)
    away = np.abs(ebclip.from_565(ebclip.to_565(near)).astype(int) - near).max(axis=(0, 1))
    assert (away <= [5, 3, 5]).all()


@pytest.mark.parametrize("lengths", [[1], [2], [3], [127, 1], [128], [129], [130], [131], [258], [259], [1000],
                                     [1, 3, 1, 129, 2, 2, 130, 1], [5, 4, 3, 2, 1, 1, 1, 1] * 50])
def test_runs_of_any_length(lengths):
    pixels = np.concatenate([np.full(n, 1 + i, np.uint16) for i, n in enumerate(lengths)])
    packed = ebclip._pack(pixels)
    back, used = ebclip._unpack(b"??" + packed + b"??", 2, len(pixels))
    assert np.array_equal(back, pixels) and used == 2 + len(packed)


def test_pixels_that_do_not_repeat_take_little_more_than_themselves():
    data = ebclip.encode([noise(1)], [100])
    assert len(data) < 2 * SIZE * SIZE * 1.01
    assert len(ebclip.encode([plain((9, 99, 200))], [100])) < 1500


def test_what_goes_in_comes_out():
    pictures = [noise(1), noise(1), noise(2), with_square(0, 0), with_square(200, 200), plain(), noise(3)]
    clip = ebclip.decode(ebclip.encode(pictures, [50, 60, 70, 80, 90, 100, 110], times=4))
    assert clip.times == 4
    # The first two are the same, so they are one that stays longer.
    assert clip.milliseconds == [110, 70, 80, 90, 100, 110]
    assert all(same_colours(a, b) for a, b in zip(pictures[1:], clip.pictures))


def test_only_what_changes_is_stored():
    still = noise(4)
    moved = still.copy()
    moved[100:110, 30:50] = 0
    one, two = len(ebclip.encode([still], [100])), len(ebclip.encode([still, moved], [100, 100]))
    assert two - one < 200
    clip = ebclip.decode(ebclip.encode([still, moved], [100, 100]))
    assert same_colours(clip.pictures[1], moved)


def test_no_faster_than_the_display():
    pictures = [with_square(i, i) for i in range(100)]
    clip = ebclip.decode(ebclip.encode(pictures, [10] * 100))
    assert sum(clip.milliseconds) == 1000 and len(clip.pictures) == 25
    assert min(clip.milliseconds) >= ebclip.FASTEST_MS
    # The time of those that are left out, also at the end and when all of them are quick.
    assert ebclip._pace([10, 50, 10]) == [(1, 70)] and ebclip._pace([5, 5]) == [(1, 33)]


def test_short_animations_are_shown_again_and_long_stays_split():
    moving = [with_square(0, 0), with_square(50, 50)]
    assert ebclip.decode(ebclip.encode(moving, [500, 500])).times == 3
    assert ebclip.decode(ebclip.encode(moving, [2000, 2000])).times == 1
    assert ebclip.decode(ebclip.encode(moving, [500, 500], times=1000)).times == 255
    long = ebclip.decode(ebclip.encode([moving[0], moving[1]], [150_000, 100]))
    assert long.times == 1 and sum(long.milliseconds) == 150_100 and max(long.milliseconds) == 0xFFFF
    assert same_colours(long.pictures[2], moving[0]) and same_colours(long.pictures[-1], moving[1])
    # Two that are the same, for longer than one can stay.
    held = ebclip.decode(ebclip.encode([moving[0], moving[0]], [60_000, 60_000]))
    assert held.milliseconds == [60_000, 60_000]


@pytest.mark.parametrize("pictures, milliseconds", [([], []), ([plain()], []), ([plain()[:, :100]], [100]),
                                                    ([plain()[..., 0]], [100])])
def test_what_cannot_be_a_clip(pictures, milliseconds):
    with pytest.raises(ValueError):
        ebclip.encode(pictures, milliseconds)


def test_files_that_are_not_clips():
    good = ebclip.encode([with_square(9, 9), with_square(99, 99)], [100, 100])
    ebclip.decode(good)
    outside, too_many = bytearray(good), bytearray(good)
    outside[14] = 1
    too_many[17] = 200
    for bad in (b"", b"GIF89a" + bytes(20), good[:-1], good[:15], b"EBC1" + bytes(20), bytes(outside),
                bytes(too_many)):
        with pytest.raises(ValueError):
            ebclip.decode(bad)


# ------------------------------------------------------------- images and videos


def saved(images, form, **options):
    file = io.BytesIO()
    images[0].save(file, form, append_images=images[1:], save_all=len(images) > 1, **options)
    return file.getvalue()


def test_an_animated_gif():
    images = [Image.fromarray(with_square(10 * i, 10 * i)).resize((400, 300)) for i in range(5)]
    data = saved(images, "GIF", duration=[40, 80, 120, 10, 0], loop=0)
    pictures, milliseconds = ebclip.read_image(data)
    assert len(pictures) == 5 and milliseconds == [40, 80, 120, 20, 100]
    clip = ebclip.decode(ebclip.convert(data))
    assert len(clip.pictures) == 4 and sum(clip.milliseconds) == 360 and clip.times == 9


def test_a_picture_is_cut_square_and_stays():
    # The left and right thirds are red; what is left is green.
    wide = Image.new("RGB", (900, 300), (0, 255, 0))
    wide.paste((255, 0, 0), (0, 0, 300, 300))
    wide.paste((255, 0, 0), (600, 0, 900, 300))
    clip = ebclip.decode(ebclip.convert(saved([wide], "PNG")))
    assert clip.milliseconds == [ebclip.STILL_MS] and clip.times == 1
    middle = clip.pictures[0][20:-20, 20:-20]
    assert (middle == (0, 255, 0)).all()


def test_transparent_is_black_and_photos_stand_upright():
    pictures, _ = ebclip.read_image(saved([Image.new("RGBA", (50, 50), (255, 255, 255, 0))], "PNG"))
    assert not pictures[0].any()
    # A photo of a phone held upright: the pixels lie on their side, and a tag says so.
    lying = Image.new("RGB", (240, 240))
    lying.paste((255, 255, 255), (0, 0, 120, 240))
    exif = Image.Exif()
    exif[0x0112] = 6
    pictures, _ = ebclip.read_image(saved([lying], "JPEG", exif=exif))
    assert pictures[0][:100].min() > 200 and pictures[0][140:].max() < 50


def test_images_that_are_too_much():
    with pytest.raises(ebclip.NotAnImage):
        ebclip.convert(b"no image at all")
    huge = saved([Image.new("1", (8000, 8000))], "PNG")
    with pytest.raises(ValueError, match="too large"):
        ebclip.convert(huge)


def test_a_long_animation_ends_early():
    images = [Image.fromarray(with_square(i, i)) for i in range(20)]
    pictures, milliseconds = ebclip.read_image(saved(images, "GIF", duration=50), most=7)
    assert len(pictures) == len(milliseconds) == 7


def test_a_video(tmp_path):
    cv2 = pytest.importorskip("cv2")
    path = tmp_path / "video.avi"
    writer = cv2.VideoWriter(str(path), cv2.VideoWriter_fourcc(*"MJPG"), 60, (480, 320))
    for i in range(120):
        frame = np.zeros((320, 480, 3), np.uint8)
        frame[:, :, 0] = 255                    # blue, in cv2's order
        frame[100:200, 100 + i:200 + i] = 255
        writer.write(frame)
    writer.release()
    clip = ebclip.decode(ebclip.convert(path))
    assert 55 <= len(clip.pictures) <= 61
    assert sum(clip.milliseconds) == pytest.approx(2000, abs=40)
    r, g, b = clip.pictures[0][5, 5]
    assert b > 200 and r < 60 and g < 60


def test_a_clip_stays_as_it_is(tmp_path):
    clip = ebclip.encode([plain((9, 9, 200)), with_square(10, 10), plain()], [1000, 500, 2000])
    path = tmp_path / "wave.gif"            # whatever its name
    path.write_bytes(clip)
    assert ebclip.convert(clip) == ebclip.convert(path) == ebclip.convert(str(path)) == clip
    with pytest.raises(ValueError, match="cut short"):
        ebclip.convert(clip[:-1])
    # Only the pictures that begin before some moment.
    assert [ebclip.decode(clip, ms).milliseconds for ms in (1, 1000, 1001, 1500, 9999)] == [
        [1000], [1000], [1000, 500], [1000, 500], [1000, 500, 2000]]


def test_a_file_that_is_neither(tmp_path):
    pytest.importorskip("cv2")
    path = tmp_path / "notes.txt"
    path.write_text("nothing to see")
    with pytest.raises(ValueError, match="not an image or a video"):
        ebclip.convert(path)


# --------------------------------------------------------------- the command


def test_the_command(tmp_path, capsys):
    gif, clip = tmp_path / "party.gif", tmp_path / "wave.ebc"
    gif.write_bytes(saved([Image.fromarray(with_square(10 * i, 0)) for i in range(4)], "GIF", duration=100))
    assert ebclip.main([str(gif), str(clip)]) == 0
    assert "4 pictures, 0.4 s, shown 8 times, " in capsys.readouterr().out
    assert ebclip.main(["--info", str(clip)]) == 0
    assert "wave.ebc: 4 pictures" in capsys.readouterr().out
    assert ebclip.main(["--info", str(gif)]) == 1
    assert "not a clip" in capsys.readouterr().err
    assert ebclip.main([str(tmp_path / "missing.gif"), str(clip)]) == 1
    assert ebclip.main([]) == 2
    assert "usage" in capsys.readouterr().err


def test_as_a_program(tmp_path):
    Image.new("RGB", (64, 64), (1, 2, 3)).save(tmp_path / "one.png")
    done = subprocess.run([sys.executable, ebclip.__file__, "one.png", "one.ebc"], cwd=tmp_path, text=True,
                          capture_output=True)
    assert done.returncode == 0 and "1 pictures, 4.0 s, 2 KB" in done.stdout
    assert ebclip.decode((tmp_path / "one.ebc").read_bytes()).times == 1
