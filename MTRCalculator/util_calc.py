import os
import json
import math
import codecs
import logging
from decimal import ROUND_HALF_UP, Decimal

from nations import NAMES
from items import vehicles
from constants import VEHICLE_CLASSES
from soft_exception import SoftException


logger = logging.getLogger(__name__)


BASE_CONFIG_PATH = os.path.join(os.getcwd(), 'mods', 'configs', 'mtrCalculator')
MAIN_SEGMENTS_PATH = os.path.join(BASE_CONFIG_PATH, 'main_segments.json')
MAIN_COEFS_AVERAGES_PATH = os.path.join(BASE_CONFIG_PATH, 'main_coefs_averages.json')
DEFAULT_AVG_PATH = os.path.join(BASE_CONFIG_PATH, 'default_avg.json')
DEFAULT_SEG_PATH = os.path.join(BASE_CONFIG_PATH, 'default_seg.json')


def get_coefs_average():
    with codecs.open(MAIN_COEFS_AVERAGES_PATH, 'r', 'utf-8') as file:
        data = json.load(file)
    return data


def get_wtr_segmets():
    with codecs.open(MAIN_SEGMENTS_PATH, 'r', 'utf-8') as file:
        data = json.load(file)
    return data


def get_default_avg():
    with codecs.open(DEFAULT_AVG_PATH, 'r', 'utf-8') as file:
        data = json.load(file)
    return data


def get_default_seg():
    with codecs.open(DEFAULT_SEG_PATH, 'r', 'utf-8') as file:
        data = json.load(file)
    return data


class classproperty(property):
    def __init__(self, fget, *arg, **kw):
        super(classproperty, self).__init__(fget, *arg, **kw)
        self.__doc__ = fget.__doc__

    # pylint: disable=no-self-argument
    def __get__(desc, self, cls):
        return desc.fget(cls)


class Constants:
    """
    Class with property which returns all class attributes
    """

    @classproperty
    def ALL(self):
        return list(getattr(self, i) for i in self.__dict__ if i[:1] != '_')


class VEHICLE_CHARS(Constants):
    DAMAGE_DEALT_AVG = 'damage_dealt_avg'
    DAMAGE_BLOCKED_AVG = 'damage_blocked_avg'
    DAMAGE_DEALT_AND_ASSISTED_AVG = 'damage_dealt_and_assisted_avg'
    FRAGS_AVG = 'frags_avg'
    SURVIVED_RATE = 'survived_rate'


class PERIOD(Constants):
    DAY = 'day'
    MONTH = 'month'
    OVERALL = 'overall'


MAX_RETRIES = 5
RETRY_INTERVAL = 0.1

ROUND_PRECISION = 8

EXCLUDED_CHARS_FOR_BETA = set([VEHICLE_CHARS.SURVIVED_RATE])


class CoefficientsNotFound(Exception):
    pass


class LogicError(Exception):
    pass


class SpecificDataIsNonAvailable(Exception):
    pass


class DefaultVehicleCoefs:
    def __init__(self):
        self.__default_avg = get_default_avg()

    def __getitem__(self, vehCD):
        _, nationID, vehID = vehicles.parseIntCompactDescr(vehCD)
        vehDescr = vehicles.VehicleDescr(typeID=(nationID, vehID))
        level = str(vehDescr.level)
        vehType = set(VEHICLE_CLASSES).intersection(vehDescr.type.tags).pop()
        nation = NAMES[nationID]
        if nation in self.__default_avg and level in self.__default_avg[nation] and \
                vehType in self.__default_avg[nation][level]:
            return self.__default_avg[nation][level][vehType]
        
        logger.info("nation is: {}; level is: {}; vehType is: {}".format(nation, level, vehType))
        raise SoftException("Don't have default average coef for vehCD: ", vehCD)
    

class DefaultSegments:
    def __init__(self):
        self.__default_seg = get_default_seg()

    def __getitem__(self, vehCD):
        _, nationID, vehID = vehicles.parseIntCompactDescr(vehCD)
        vehDescr = vehicles.VehicleDescr(typeID=(nationID, vehID))
        level = str(vehDescr.level)
        type = set(VEHICLE_CLASSES).intersection(vehDescr.type.tags).pop()
        nation = NAMES[nationID]
        if nation in self.__default_seg and level in self.__default_seg[nation] and \
                type in self.__default_seg[nation][level]:
            return self.__default_seg[nation][level][type]

        raise Exception("Don't have default segments coef for vehCD: ", vehCD)


class WTRCoefsStore(object):
    __slots__ = ('_default_vehicle_coefs', '_default_segments', '_vehicle_coefs', '_settings_coefs', '_segments')

    def __init__(self):
        self._default_vehicle_coefs = DefaultVehicleCoefs()
        self._default_segments = DefaultSegments()
        self._vehicle_coefs = get_coefs_average()['data'].get('per_vehicle', None)
        self._settings_coefs = get_coefs_average()['data'].get('settings', None)
        self._segments = get_wtr_segmets()['data']

    def get_settings_coefs(self):
        if not self._settings_coefs:
            raise CoefficientsNotFound("Settings for coefficients not found")
        return self._settings_coefs

    def get_segments_data(self, vehicle_cd):
        return self._segments.get(str(vehicle_cd)) or self._default_segments[vehicle_cd]

    def get_coefs_data(self, vehicle_cd):
        return self._vehicle_coefs.get(str(vehicle_cd)) or self._default_vehicle_coefs[vehicle_cd]

    def get_gtb_level_coef(self, vehCD):
        if not self._settings_coefs:
            raise CoefficientsNotFound("gtb_level_coef not found")

        _, nationID, vehID = vehicles.parseIntCompactDescr(vehCD)
        vehDescr = vehicles.VehicleDescr(typeID=(nationID, vehID))
        level = str(vehDescr.level)

        if level not in self._settings_coefs['gtb_level_coef']:
            raise CoefficientsNotFound("gtb_level_coef not found")

        return self._settings_coefs['gtb_level_coef'][level]


class MTRCalculator:

    def __init__(self):
        self.wtr_store = WTRCoefsStore()

    def calculate_for_vehicle(self, vehicle_cd, averages):
        """
        Calculates WTR for vehicle for particular period.

        :param int vehicle_cd: Vehicle compact descriptor.
        :param dict averages: Average values of collected points, such as "damage_dealt_avg", "damage_blocked_avg",
            "damage_assisted_avg", "survived_rate".

        :return: Calculated vehicle's rating for period.
        :rtype: float
        """
        coefs = self.wtr_store.get_coefs_data(vehicle_cd)

        actual_chars_of_vehicle = [key for key in coefs['detailed_coefs'] if coefs['detailed_coefs'][key]]
        given_averages = set((averages or {}).keys())
        not_enough_averages = set(actual_chars_of_vehicle) - given_averages
        if not_enough_averages:
            raise ValueError('You need to provide this averages for calculation: {}'.format(not_enough_averages))

        segments_data = self.wtr_store.get_segments_data(vehicle_cd)
        given_segments = set((segments_data or {}).keys())
        not_enough_segments = set(actual_chars_of_vehicle) - given_segments
        if not_enough_segments:
            raise ValueError('You need to provide this segments for calculation: {}'.format(not_enough_segments))

        # Calculate parts for alpha (IndividualSBR-301)
        segment_nums = []
        ai_coefs = []
        npt = {}
        global_coefs = self.wtr_store.get_settings_coefs()

        for char in actual_chars_of_vehicle:
            segment_num, max_segment_num = self._get_segment_nums(char, vehicle_cd, averages[char])

            segment_nums.append(segment_num / float(max_segment_num) * coefs['detailed_coefs'][char])
            ai_coefs.append(coefs['detailed_coefs'][char])

        # Calculate alpha
        # alpha = round(sum(fractile_numi / fractiles * Ai) / sum(Ai) * Alpha_Aud;8)
        ai_sum = math.fsum(ai_coefs)

        alpha = decimal_round(
            math.fsum(segment_nums) / float(ai_sum) * coefs.get('alpha_aud', 1), ROUND_PRECISION
        )

        if alpha > 1:
            alpha = 1.0

        # Calculate beta (IndividualSBR-501)
        # beta_part =  -1 + sum(NPTi * Ai) / sum(Ai)
        # if beta_part > 0
        #   beta = round(arctg((-1 + sum(NPTi * Ai)/sum(Ai))Beta_Aud*Beta_Norm);8) + Beta_Offset
        # else
        #   beta = round(arctg((-1 + sum(NPTi * Ai)/sum(Ai)));8) + Beta_Offset

        # Not all characteristics must be used for beta calculation
        ai_coefs_for_beta = []
        actual_chars_for_beta = set(actual_chars_of_vehicle) - EXCLUDED_CHARS_FOR_BETA
        for char in actual_chars_for_beta:
            ai_coefs_for_beta.append(coefs['detailed_coefs'][char])

            # Normalized player statistic (IndividualSBR-401)
            npt[char] = decimal_round(averages[char] / float(coefs['avg_values'][char]), ROUND_PRECISION)

        npt_on_coefs = [npt[i] * coefs['detailed_coefs'][i] for i in actual_chars_for_beta]

        beta_part = -1 + math.fsum(npt_on_coefs) / math.fsum(ai_coefs_for_beta)
        if beta_part > 0:
            beta = math.atan(
                beta_part * coefs.get('beta_aud', 1) * global_coefs.get('beta_norm', 1)
            ) + global_coefs['beta_offset']
        else:
            beta = math.atan(beta_part) + global_coefs['beta_offset']
        beta = decimal_round(beta, ROUND_PRECISION)

        # Calculate WTR for vehicle (IndividualSBR-601)
        # WTRTP = alpha * alpha_weight + beta * beta_weight
        wtr_tp = decimal_round(
            alpha * global_coefs['alpha_weight'] + beta * global_coefs['beta_weight'], ROUND_PRECISION
        )

        return wtr_tp

    def calculate_for_account(self, rating_for_vehicles, period):
        """
        Calculates WTR for account using statistic for all vehicles which has been used by player in particular slice.

        :param dict rating_for_vehicles:
            Dict with below structure::

                {VEHICLE_CD: (WTR_FOR_VEHICLE, BATTLES_ON_VEHICLE_COUNT)}

            where::

                WTR_FOR_VEHICLE - rating, calculated with `calculate_for_vehicle` function earlier for this vehicle,
                BATTLES_ON_VEHICLE_COUNT - number of battles participated by player on this vehicle for period.

        :param str period: One of 'day', 'month', 'overall'.

        :return: Calculated rating for account.
        :rtype: float
        """

        # AccSBR-103
        #        sum(SBRTP * BattlesSBRTP * AudienceCoefficientT * level_coefsT * category_coefT)
        # SBRA = ------------------------------------------------------------------------------ * good_tanks_bonus
        #                                       sum(BattlesSBRTP)
        battles_sum = 0
        wtr_sum_elems = []
        for vehicle_cd in rating_for_vehicles:
            coefs = self.wtr_store.get_coefs_data(vehicle_cd)
            wtr_for_vehicle, battles_on_vehicle = rating_for_vehicles[vehicle_cd]
            wtr_sum_elems.append(
                wtr_for_vehicle * battles_on_vehicle *
                coefs['level_coef'] * coefs['category_coef']
            )
            battles_sum += battles_on_vehicle

        good_tanks_bonus = self._calculate_good_tanks_bonus(rating_for_vehicles, period)
        wtr_a = decimal_round(math.fsum(wtr_sum_elems) * good_tanks_bonus / battles_sum, ROUND_PRECISION)

        return wtr_a

    def _calculate_good_tanks_bonus(self, rating_for_vehicles, period):
        global_coefs = self.wtr_store.get_settings_coefs()

        gt = 0
        for vehicle_cd, data in rating_for_vehicles.items():
            wtr, battles_count = data
            gt_level_coef = self.wtr_store.get_gtb_level_coef(vehicle_cd)
            if battles_count >= global_coefs['gtb_min_bat'][period]:
                if wtr < global_coefs['wtr_gtc_min']:
                    wtr = global_coefs['wtr_gtc_min']
                elif wtr > global_coefs['wtr_gtc_max']:
                    wtr = global_coefs['wtr_gtc_max']

                rss = (wtr - global_coefs['wtr_gtc_min']) / float(global_coefs['wtr_gtc_max'] - global_coefs[
                    'wtr_gtc_min'])
                gt += (3 * rss ** 2 - 2 * rss ** 3) * gt_level_coef

        # good_tanks_bonus = round(1 + MIN(GT, gtb_max_points) / gtb_K, 5)
        gtb_max_points = global_coefs['gtb_max_points'][period]
        gtb_K = global_coefs['gtb_K'][period]
        good_tanks_coef = decimal_round(1 + min(decimal_round(gt, 5), gtb_max_points) / float(gtb_K), 5)

        return good_tanks_coef

    @classmethod
    def calculate_for_n_slices(cls, rating_for_slices):
        """
        Calculates weighted average rating for particular vehicle for N periods (slices).

        :param list rating_for_slices:
            List with below structure::

                [(WTR_FOR_VEHICLE, BATTLES_ON_VEHICLE_IN_PERIOD), (WTR_FOR_VEHICLE, BATTLES_ON_VEHICLE_IN_PERIOD), ...]

            where::

                WTR_FOR_VEHICLE - rating, calculated for particular vehicle and period earlier,
                BATTLES_ON_VEHICLE_IN_PERIOD - number of battles participated by player on this vehicle for period.

        :return: Calculated weighted average rating for N periods.
        :rtype: int
        """
        # IndividualSBR - 701
        # SBRTNP = round(sum(SBRTi * BattlesSBRTi) / sum(BattlesSBRTi))
        wtr_sum_elem = []
        battles_sum = 0
        for wtr_for_vehicle, battles_on_vehicle in rating_for_slices:
            wtr_sum_elem.append(wtr_for_vehicle * battles_on_vehicle)
            battles_sum += battles_on_vehicle

        wtr_tnp = decimal_round(math.fsum(wtr_sum_elem) / float(battles_sum), ROUND_PRECISION)

        return wtr_tnp

    def _get_segment_nums(self, char, vehicle_cd, average_value):
        segment_num = None
        segments_data = self.wtr_store.get_segments_data(vehicle_cd)

        round_average_value = decimal_round(average_value, ROUND_PRECISION)
        for segment in segments_data[char]['segment_data']:
            if segment['value'][0] <= round_average_value <= segment['value'][1]:
                segment_num = segment['num']
                break

        if segment_num is None:
            raise LogicError("Value didn't catch in any segment: {}, {}, vehicle_cd: {}".format(
                char, average_value, vehicle_cd
            ))

        return segment_num, segments_data[char]['max_segment_num']


def decimal_round(number, precision=0, rounding=ROUND_HALF_UP):
    decimal_for_processing = number
    if not isinstance(number, Decimal):
        decimal_for_processing = Decimal(str(number))

    rounded = decimal_for_processing.quantize(Decimal(10) ** -precision, rounding=rounding)
    if precision == 0:
        return int(rounded)
    else:
        return float(rounded)


def calculate_mtr_for_vehicle(new_wtr, new_battle_count, wtr_sliced, battles_count_sliced):
    if new_wtr is None:
        return wtr_sliced

    if wtr_sliced is None:
        return new_wtr

    battles_count = new_battle_count + battles_count_sliced

    if battles_count != 0:
        average_wtr = old_round(
            ((wtr_sliced * battles_count_sliced) + (new_wtr * new_battle_count)) / float(battles_count),
            places=8
        )
        return average_wtr
    else:
        return None


def old_round(value, places=0, as_decimal=False):
    """
    >>> round(0.5)
    1
    >>> round(0.49)
    0
    >>> round(0.49, 1)
    0.5
    >>> round(0.49, 1, True)
    Decimal('0.5')
    """
    q = Decimal(10) ** -places

    result = Decimal(value).quantize(q, rounding=ROUND_HALF_UP)

    if as_decimal:
        return result

    if places == 0:
        return int(result)
    else:
        return float(result)

