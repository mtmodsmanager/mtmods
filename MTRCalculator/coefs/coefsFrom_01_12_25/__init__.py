import os

from default_avg import default_average
from main_coefs_averages import mtr_coefs_averages
from default_seg import default_segments
from main_segments import mtr_segments


__all__ = ['default_average', 'mtr_coefs_averages', 'default_segments', 'mtr_segments']


PATH_TO_DIR = os.path.dirname(os.path.abspath(__file__))