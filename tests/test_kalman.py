import numpy as np
import pytest

from src.kalman import KalmanFilter, q_discrete_white_noise


def _constant_velocity_filter(measurement_noise=1.0):
    kf = KalmanFilter(dim_x=2, dim_z=1)
    kf.F = np.array([[1.0, 1.0], [0.0, 1.0]])
    kf.H = np.array([[1.0, 0.0]])
    kf.P *= 100.0
    kf.R = np.array([[measurement_noise]])
    kf.Q = q_discrete_white_noise(2, dt=1.0, var=0.01)
    return kf


def test_rejects_invalid_dimensions():
    with pytest.raises(ValueError):
        KalmanFilter(dim_x=0, dim_z=1)


def test_converges_on_constant_signal():
    kf = _constant_velocity_filter()
    kf.x = np.array([[0.0], [0.0]])

    for _ in range(60):
        kf.predict()
        kf.update(100.0)

    assert kf.x[0] == pytest.approx(100.0, abs=1.0)
    assert kf.x[1] == pytest.approx(0.0, abs=0.5)


def test_estimates_constant_velocity():
    """A target moving -5 units/step should yield a velocity estimate near -5."""
    kf = _constant_velocity_filter()
    kf.x = np.array([[500.0], [0.0]])

    position = 500.0
    for _ in range(80):
        position -= 5.0
        kf.predict()
        kf.update(position)

    assert kf.x[1] == pytest.approx(-5.0, abs=0.5)
    assert kf.x[0] == pytest.approx(position, abs=5.0)


def test_smooths_noisy_measurements():
    """Filtered output should be closer to truth than the raw measurements."""
    rng = np.random.default_rng(42)
    kf = _constant_velocity_filter(measurement_noise=25.0)
    kf.x = np.array([[100.0], [0.0]])

    truth = 100.0
    raw_err, filt_err = [], []
    for _ in range(100):
        measurement = truth + rng.normal(0, 5.0)
        kf.predict()
        kf.update(measurement)
        raw_err.append(abs(measurement - truth))
        filt_err.append(abs(kf.x[0].item() - truth))

    assert np.mean(filt_err) < np.mean(raw_err)


def test_covariance_stays_positive_semidefinite():
    """The Joseph-form update must keep P valid over a long run."""
    kf = _constant_velocity_filter()
    kf.x = np.array([[10.0], [0.0]])

    for i in range(500):
        kf.predict()
        kf.update(10.0 + (i % 3))

    eigenvalues = np.linalg.eigvalsh(kf.P)
    assert np.all(eigenvalues > -1e-9)
    assert np.all(np.isfinite(kf.P))


def test_singular_covariance_does_not_produce_nan():
    kf = KalmanFilter(dim_x=2, dim_z=1)
    kf.H = np.array([[1.0, 0.0]])
    kf.R = np.array([[0.0]])
    kf.P = np.zeros((2, 2))
    kf.x = np.array([[1.0], [0.0]])

    kf.update(5.0)

    assert np.all(np.isfinite(kf.x))


def test_q_discrete_white_noise_is_symmetric():
    q = q_discrete_white_noise(2, dt=1.0, var=1.0)
    assert q.shape == (2, 2)
    assert np.allclose(q, q.T)

    with pytest.raises(ValueError):
        q_discrete_white_noise(5)
