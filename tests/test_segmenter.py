import numpy as np

from meeting_puck.segmenter import Segmenter

SR = 16_000


class FakeVad:
    def __init__(self):
        self.fed = []

    def accept_waveform(self, samples):
        self.fed.append(np.array(samples))

    def empty(self):
        return True

    def flush(self):
        pass


def _seg():
    vad = FakeVad()
    return Segmenter(vad, window=512, sample_rate=SR, delay_s=0.5), vad


def test_audio_is_delayed():
    s, vad = _seg()
    s.feed(np.ones(SR // 4, np.float32))  # 0.25 s: still inside the delay
    assert vad.fed == []
    s.feed(np.ones(SR, np.float32))  # now the first block is old enough
    assert s.processed == 0.25
    assert all(len(c) == 512 for c in vad.fed)


def test_discard_recent_zeroes_delayed_audio():
    s, vad = _seg()
    s.feed(np.ones(SR // 4, np.float32))
    s.discard_recent()
    s.feed(np.ones(SR, np.float32))
    released = np.concatenate(vad.fed)
    assert not released[: SR // 4 - 512].any()


def test_flush_pushes_everything():
    s, vad = _seg()
    s.feed(np.ones(1000, np.float32))
    s.flush()
    assert sum(len(c) for c in vad.fed) >= 1000
