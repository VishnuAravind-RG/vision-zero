"""A minimal, dependency-free linear Kalman filter.

VISION-ZERO only needs two small linear filters (a 2-state distance filter and
a 7-state bounding-box filter), so we implement them here with numpy rather
than depending on `filterpy`, which is unmaintained and a frequent source of
install failures.

The update step uses the Joseph form of the covariance update, which stays
positive-semi-definite under floating-point error where the shorter
`(I - KH)P` form can drift negative over long runs.
"""

from __future__ import annotations

import numpy as np


class KalmanFilter:
    """Standard discrete-time linear Kalman filter.

    Attributes are the conventional symbols and are meant to be assigned
    directly by the caller after construction:

        x  state estimate            (dim_x, 1)
        P  state covariance          (dim_x, dim_x)
        F  state transition model    (dim_x, dim_x)
        H  measurement model         (dim_z, dim_x)
        R  measurement noise         (dim_z, dim_z)
        Q  process noise             (dim_x, dim_x)
    """

    def __init__(self, dim_x: int, dim_z: int) -> None:
        if dim_x < 1 or dim_z < 1:
            raise ValueError("dim_x and dim_z must both be >= 1")

        self.dim_x = dim_x
        self.dim_z = dim_z

        self.x = np.zeros((dim_x, 1))
        self.P = np.eye(dim_x)
        self.F = np.eye(dim_x)
        self.H = np.zeros((dim_z, dim_x))
        self.R = np.eye(dim_z)
        self.Q = np.eye(dim_x)

        self._I = np.eye(dim_x)

    def predict(self) -> None:
        """Advance the state estimate one time step."""
        self.x = self.F @ self.x
        self.P = self.F @ self.P @ self.F.T + self.Q

    def update(self, z) -> None:
        """Fold a measurement `z` into the state estimate."""
        z = np.reshape(np.asarray(z, dtype=float), (self.dim_z, 1))

        y = z - self.H @ self.x                      # innovation
        S = self.H @ self.P @ self.H.T + self.R      # innovation covariance

        try:
            K = self.P @ self.H.T @ np.linalg.inv(S)
        except np.linalg.LinAlgError:
            # Singular innovation covariance: skip the correction rather than
            # poisoning the state with NaNs.
            return

        self.x = self.x + K @ y

        I_KH = self._I - K @ self.H
        self.P = I_KH @ self.P @ I_KH.T + K @ self.R @ K.T


def q_discrete_white_noise(dim: int, dt: float = 1.0, var: float = 1.0) -> np.ndarray:
    """Process-noise covariance for a discrete constant-velocity/accel model.

    Models the noise as a random step in the highest-order term, held constant
    across the interval `dt`, with variance `var`.
    """
    if dim == 2:
        q = np.array([[0.25 * dt**4, 0.5 * dt**3],
                      [0.5 * dt**3, dt**2]])
    elif dim == 3:
        q = np.array([[0.25 * dt**4, 0.5 * dt**3, 0.5 * dt**2],
                      [0.5 * dt**3, dt**2, dt],
                      [0.5 * dt**2, dt, 1.0]])
    else:
        raise ValueError("q_discrete_white_noise supports dim of 2 or 3")

    return q * var
