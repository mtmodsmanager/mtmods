# -*- coding: utf-8 -*-

import os
import copy
import math
import json
import types
import codecs
import logging

import BigWorld
import constants
from Event import Event
from items import vehicles
from helpers import dependency
from Avatar import PlayerAvatar
from constants import ARENA_BONUS_TYPE
from frameworks.wulf import WindowLayer
from skeletons.gui.shared import IItemsCache
from BattleFeedbackCommon import BATTLE_EVENT_TYPE
from gui.shared.personality import ServicesLocator
from skeletons.gui.app_loader import GuiGlobalSpaceID
from gui.Scaleform.framework.entities.View import View
from skeletons.gui.battle_session import IBattleSessionProvider
from gui.impl.lobby.achievements.profile_utils import getRating
from gui.battle_control.battle_constants import VEHICLE_VIEW_STATE
from gui.battle_control.battle_session import BattleSessionProvider
from gui.Scaleform.framework.managers.loaders import SFViewLoadParams
from gui.battle_control.controllers.feedback_events import _unpackDamage
from gui.Scaleform.framework import g_entitiesFactories, ViewSettings, ScopeTemplates

from util_calc import MTRCalculator, SoftException, calculate_mtr_for_vehicle, PERIOD


logger = logging.getLogger(__name__)
# logger.setLevel("DEBUG")


CONFIG_PATH = os.path.join(os.getcwd(), 'mods', 'configs', 'mtrCalculator', 'mtrCaculator.json')

BATTLE_INJECTOR  = "MTREfficiencyInjector"
BATTLE_VIEW = "MTREfficiencyUI"
SWF_FILENAME = "mtrCalculator.swf"


def override(holder, name, wrapper=None, setter=None):
    if wrapper is None:
        return lambda wrapper, setter=None: override(holder, name, wrapper, setter)
    else:
        target = getattr(holder, name)
        wrapped = lambda *a, **kw: wrapper(target, *a, **kw)
        if not isinstance(holder, types.ModuleType) and isinstance(target, types.FunctionType):
            setattr(holder, name, staticmethod(wrapped))
        elif isinstance(target, property):
            prop_getter = lambda *a, **kw: wrapper(target.fget, *a, **kw)
            prop_setter = target.fset if not setter else (lambda *a, **kw: setter(target.fset, *a, **kw))
            setattr(holder, name, property(prop_getter, prop_setter, target.fdel))
        else:
            setattr(holder, name, wrapped)
        return


class ConfigManager:
    def __init__(self, filepath):
        self.filepath = filepath
        self._data = {}
        self.load()

    @property
    def settings(self):
        return self._data

    def load(self):
        dir = os.path.dirname(self.filepath)
        if not os.path.exists(dir):
            os.makedirs(dir)
        try:
            with codecs.open(self.filepath, 'r', 'utf-8') as file:
                self._data = json.load(file)
        except (IOError, ValueError):
            logger.error("Ошибка при загрузке конфигурации. Устанавливаются значения по умолчанию.")
            self.setDefaults()

    def save(self):
        with codecs.open(self.filepath, 'w', 'utf-8') as file:
            json.dump(self._data, file, indent=4, ensure_ascii=False)
    
    def updateSettings(self, settingName, value):
        self._data[settingName] = value

    def setDefaults(self):
        """Устанавливает конфигурацию по умолчанию."""
        self._data = {
            "offset": [0, 0]
        }


class MTRDataCollector:
    def __init__(self):
        self.__vehiclesData = {}
        self.__accountData = {}
        self.__isLoad = False

    def loadData(self):
        logger.debug("%s.loadData;" % self.__class__.__name__)
        dossierIterator = ServicesLocator.itemsCache.items.getVehicleDossiersIterator()
        for intCD, dossier in dossierIterator:
            if dossier['a15x15']['battlesCount'] <= 0:
                continue
            self.__vehiclesData[str(intCD)] = self.setVehicleData(intCD, dossier)
        self.setAccountData()
        self.__isLoad = True

    def setVehicleData(self, intCD, dossier):
        """
        :param intCD: int
        :param dossier: common.dossiers2.common.DossierDescr.DossierDescr
        """
        return {
            "damage_blocked": dossier['a15x15_2']['damageBlockedByArmor'],
            "vehicle_cd": intCD,
            "frags": dossier['a15x15']['frags'],
            "damage_dealt": dossier['a15x15']['damageDealt'],
            "mtr": 0,
            "battles_count_sliced": 0, # нужно понять, где получать
            # Стоит перепроверить, что это именно сумма этих трех показателей
            "damage_assisted": dossier['a15x15_2']['damageAssistedTrack'] + \
                dossier['a15x15_2']['damageAssistedRadio'] + \
                dossier['a15x15_2']['damageAssistedStun'],
            "survived_count": dossier['a15x15']['survivedBattles'],
            "mtr_sliced": 0,
            "battles_count": dossier['a15x15']['battlesCount']
        }
    
    def setAccountData(self):
        # нужно найти, где получать. Также как и сессионные данные
        self.__accountData = {
            "account_id": 0,
            "mtr_general": getRating(),
        }

    def getAccountData(self):
        return self.__accountData

    def updateAccountData(self, mtr):
        self.__accountData['mtr_general'] = mtr

    def getVehiclesData(self):
        return self.__vehiclesData

    def updateVehicleData(self, vehID, data):
        self.__vehiclesData[str(vehID)] = data

    def isLoad(self):
        return self.__isLoad

    
class MTRData:
    def __init__(self, mtrDataCollector):
        self.__mtrDataCollector = mtrDataCollector
        self.disabled = False
        try:
            self.__mtrCalculator = MTRCalculator()
        except IOError as ex:
            logger.error("Error while trying to read config: %s" % ex)
            self.__mtrCalculator = None
            self.disabled = True
        else:
            ServicesLocator.itemsCache.onSyncCompleted += self.initData

    def initData(self, *args, **kwargs):
        logger.debug("%s.initData;" % self.__class__.__name__)
        if not self.__mtrDataCollector.isLoad():
            self.__mtrDataCollector.loadData()
        # Определяем MTR на технике
        # for vehId, data in self.__mtrDataCollector._MTRDataCollector__vehiclesData.items():
            for vehId, data in self.__mtrDataCollector.getVehiclesData().items():
                data['mtr'] = self.calculateVehicleMTR(int(vehId), data)
                logger.debug("intCD is %s; data is %s" % (vehId, data))

            logger.debug("valid account MTR is %s; calculated account MTR is %s" % (self.getAccountMTR(), self.calculateAccuntMTR()))

    def getVehicleData(self, vehID):
        # type (int) -> dict
        """ Get vehicle data

        :param vehID: Vehicle ID
        :return: Data for vehicle ID
        """
        if self.__mtrDataCollector:
            vehicleData = self.__mtrDataCollector.getVehiclesData().get(str(vehID), {})
            if vehicleData and not vehicleData.get('data_ready', False):
                self.prepareVehicleData(vehicleData)
            return vehicleData
        else:
            return dict()
        
    def getVehicleMTR(self, vehID):
        logger.debug("%s.getVehicleMTR; vehID is %s" % (self.__class__.__name__, vehID))
        if self.__mtrDataCollector:
            return self.__mtrDataCollector.getVehiclesData().get(str(vehID), {}).get('mtr', 0)
        else:
            return None

    def getAccountMTR(self):
        if self.__mtrDataCollector:
            return self.__mtrDataCollector.getAccountData().get('mtr_general', 0)
        else:
            return 0

    def calculateVehicleMTR(self, vehId, vehicleData):
        # type (int, dict) -> float
        """ Calculete mtr for vehicle

        :param vehId: int
        :param vehicleData: dict
        :return: float
        """
        self.prepareVehicleData(vehicleData)
        new_mtr = None
        try:
            new_mtr = self.__mtrCalculator.calculate_for_vehicle(vehId, vehicleData)
        except SoftException as e:
            logger.warning("Can not calculate new mtr data for vehId %s: %s" % (vehId, e))

        return calculate_mtr_for_vehicle(new_mtr, vehicleData['battles_count'], vehicleData['mtr_sliced'],
                                         vehicleData['battles_count_sliced'])

    def calculateAccuntMTR(self, _vehId=None, vehMtr=None, vehBattles=None):
        # type () -> float
        """ Calculate account mtr

        :return: float
        """
        # logger.debug("%s.calculateAccuntMTR; _vehId=%s; vehMtr=%s; vehBattles=%s" % (self.__class__.__name__, _vehId, vehMtr, vehBattles))
        if self.__mtrDataCollector.isLoad():
            mtr_for_all_time = {}
            vehiclesData = self.__mtrDataCollector.getVehiclesData()
            for vehId, stat in vehiclesData.iteritems():
                if stat['mtr'] is not None:
                    mtr_for_all_time[int(vehId)] = (stat['mtr'], stat['battles_count'] +
                                                    vehiclesData[vehId].get('battles_count_sliced', 0))
            try:
                if mtr_for_all_time:

                    # # Костыль для учета временных данных
                    if _vehId and vehMtr and vehBattles:
                        mtr_for_all_time[int(_vehId)] = (vehMtr, vehBattles)

                    return self.__mtrCalculator.calculate_for_account(mtr_for_all_time, PERIOD.OVERALL)
            except SoftException as e:
                logger.warning("Can not calculate mtr data: %s" % e)
                return None

    def prepareVehicleData(self, data):
        # type (dict) -> dict
        """ Prepare vehicle data for statistics

        :param data: Data for vehicles from mtr service
        """

        battles_count = data['battles_count']
        if 'survived_count' in data:
            if battles_count != 0:
                data['survived_rate'] = data['survived_count'] * 100 / float(battles_count)
            else:
                data['survived_rate'] = 0

        if 'damage_dealt' in data:
            if battles_count != 0:
                data['damage_dealt_avg'] = data['damage_dealt'] / float(battles_count)
            else:
                data['damage_dealt_avg'] = 0

        if 'damage_blocked' in data:
            if battles_count != 0:
                data['damage_blocked_avg'] = data['damage_blocked'] / float(battles_count)
            else:
                data['damage_blocked_avg'] = 0

        if 'damage_dealt' in data and 'damage_assisted' in data:
            if battles_count != 0:
                data['damage_dealt_and_assisted_avg'] = \
                    (data['damage_dealt'] + data['damage_assisted']) / float(battles_count)
            else:
                data['damage_dealt_and_assisted_avg'] = 0

        if 'frags' in data:
            if battles_count != 0:
                data['frags_avg'] = data['frags'] / float(battles_count)
            else:
                data['frags_avg'] = 0

        data['battle_cnt'] = battles_count

        data['data_ready'] = True
    

g_MTRDataCollector = MTRDataCollector()
g_MTRData = MTRData(g_MTRDataCollector)


class TemporaryVehicleData:
    def __init__(self, vehId):
        self.vehId = vehId
        self.data = self.getBaseData(vehId)
        logger.debug("%s.data is %s" % (self.__class__.__name__, self.data))
        # Ибо объект создается, когда бой только начинается. То есть +1 бой, когда мы выжили
        self.data['battles_count'] += 1
        self.data['survived_count'] += 1
        
    @property
    def mtr(self):
        return g_MTRData.calculateVehicleMTR(self.vehId, self.data)
    
    @property
    def mtrAcc(self):
        return g_MTRData.calculateAccuntMTR(self.vehId, self.mtr, self.data["battles_count"])
    
    def getBaseData(self, vehId):
        vehicleData = copy.deepcopy(g_MTRData.getVehicleData(vehId))
        if not vehicleData:
            vehicleData = {
                "damage_blocked": 0,
                "vehicle_cd": 0,
                "frags": 0,
                "damage_dealt": 0,
                "mtr": 0,
                "battles_count_sliced": 0,
                "damage_assisted": 0,
                "survived_count": 0,
                "mtr_sliced": 0,
                "battles_count": 0
            }
        return vehicleData
    

class Controller:
    guiSessionProvider = dependency.descriptor(IBattleSessionProvider)

    def __init__(self, viewName, appLoader=None):
        self.viewName = viewName
        self.appLoader = appLoader or ServicesLocator.appLoader
        self.appLoader.onGUISpaceEntered += self.__spaceEntered
        self.appLoader.onGUISpaceLeft += self.__spaceLeft

        self.isReEntry = True
        self.tempVehData = None
        self.validAccMtrExpectAccMtrDiff = 0
        self.onViewUpdate = Event()
        self.onGUIVisibility = Event()

    def __spaceEntered(self, spaceID):
        logger.debug("%s.__spaceEntered; spaceID is %s" % (self.__class__.__name__, spaceID))

        if spaceID == GuiGlobalSpaceID.BATTLE:
            # # Не обрабатываем вход в активный бой
            # if self.isReEntry:
            #     return
            
            if not g_MTRData.disabled:
                self.__setCurVeh()

            app = self.appLoader.getApp()
            app.loadView(SFViewLoadParams(self.viewName))

    def __spaceLeft(self, spaceID):
        if spaceID == GuiGlobalSpaceID.BATTLE:
            g_configMgr.save()
            self.isReEntry = True
            # Костыль; нужно обновить данные
            g_MTRDataCollector._MTRDataCollector__isLoad = False
            self.tempVehData = None
            self.validAccMtrExpectAccMtrDiff = 0

    def __setCurVeh(self):
        # Костыль
        logger.debug("%s.__setCurVeh; isLoad is %s" % (self.__class__.__name__, g_MTRDataCollector.isLoad()))
        if g_MTRDataCollector.isLoad():
            vehId = BigWorld.player().vehicleTypeDescriptor.type.compactDescr
            self.tempVehData = TemporaryVehicleData(vehId)
            # self.validAccMtrExpectAccMtrDiff = g_MTRDataCollector.getAccountData()['mtr_general'] - g_MTRData.calculateAccuntMTR()
            self.validAccMtrExpectAccMtrDiff = g_MTRData.calculateAccuntMTR() - g_MTRDataCollector.getAccountData()['mtr_general']
            logger.debug("calculated account MTR is %s" % g_MTRData.calculateAccuntMTR())
        logger.debug("%s.__setCurVehIntCD; tempVehData now is %s" % (self.__class__.__name__, repr(self.tempVehData)))

    def updateCurrentVisibility(self):
        player = BigWorld.player()
        arenaPeriod = player.arena.period
        # Если не входим в активный бой
        if arenaPeriod != constants.ARENA_PERIOD.BATTLE:
            self.isReEntry = False
        self.onGUIVisibility(not self.isReEntry)
        logger.debug("%s.updateCurrentVisibility; arenaPeriod is %s" % (self.__class__.__name__, arenaPeriod))

    def genDataVO(self):
        deltaVehMtr = int(round(self.tempVehData.mtr - g_MTRData.getVehicleMTR(self.tempVehData.vehId)))
        accMtr = self.tempVehData.mtrAcc + self.validAccMtrExpectAccMtrDiff
        deltaAccMtr = int(round(accMtr - g_MTRData.getAccountMTR()))
        logger.debug("validAccMtr is %s; tempVehData.mtrAcc is %s; validAccMtrExpectAccMtrDiff is %s; deltaAccMtr is %s" %\
            (g_MTRData.getAccountMTR(), self.tempVehData.mtrAcc, self.validAccMtrExpectAccMtrDiff, deltaAccMtr)
        )
        return {
            'vehicle_mtr': int(round(self.tempVehData.mtr)),
            'delta_vehicle_mtr': deltaVehMtr,
            'vehicle_indicator': 'up' if deltaVehMtr > 0 else ('down' if deltaVehMtr < 0 else 'null'),
            'account_mtr': int(round(accMtr)),
            'delta_account_mtr': deltaAccMtr,
            'account_indicator': 'up' if deltaAccMtr > 0 else ('down' if deltaAccMtr < 0 else 'null'),
        }
    
    def onBattleEvents(self, events):
        if g_MTRData.disabled:
            return
        
        player = BigWorld.player()
        # Если повторный вход или мы наблюдаем за кем-то
        observedVehID = self.guiSessionProvider.shared.vehicleState.getControllingVehicleID()
        logger.debug("isObserver is %s; observedVehID is %s; playerVehicleID is %s; isReEntry is %s" % (player.isObserver(), observedVehID, player.playerVehicleID, self.isReEntry))
        if not observedVehID == player.playerVehicleID or self.isReEntry:
            return

        cacheUpdated = False
        for event in events:
            eventType = event['eventType']
            eventDetails = event['details']

            if eventType == BATTLE_EVENT_TYPE.DAMAGE:
                eventDamage = _unpackDamage(eventDetails)
                if not eventDamage.isShot() and not eventDamage.isRam() and eventDamage.isFire():
                    pass
                self.tempVehData.data['damage_dealt'] += int(eventDamage.getDamage())
                cacheUpdated = True

            elif eventType == BATTLE_EVENT_TYPE.RADIO_ASSIST:
                eventDamage = _unpackDamage(eventDetails)
                self.tempVehData.data['damage_assisted'] += int(eventDamage.getDamage())
                cacheUpdated = True

            elif eventType == BATTLE_EVENT_TYPE.TRACK_ASSIST:
                eventDamage = _unpackDamage(eventDetails)
                self.tempVehData.data['damage_assisted'] += int(eventDamage.getDamage())
                cacheUpdated = True

            elif eventType == BATTLE_EVENT_TYPE.STUN_ASSIST:
                eventDamage = _unpackDamage(eventDetails)
                self.tempVehData.data['damage_assisted'] += int(eventDamage.getDamage())
                cacheUpdated = True

            elif eventType == BATTLE_EVENT_TYPE.TANKING:
                eventDamage = _unpackDamage(eventDetails)
                # logger.error("tanking_damage is: {}".format(int(eventDamage.getDamage())))
                self.tempVehData.data['damage_blocked'] += int(eventDamage.getDamage())
                cacheUpdated = True

            elif eventType == BATTLE_EVENT_TYPE.KILL:
                self.tempVehData.data['frags'] += 1
                cacheUpdated = True

            if cacheUpdated:
                logger.debug("cacheUpdated; eventType is %s; tempVehData.data is %s" % (eventType, self.tempVehData.data))
                self.updateView()
    
    def updateView(self):
        if self.isReEntry:
            return
        
        data = {}
        if g_MTRData.disabled:
            data = {'state': 'disable'}
        else:
            if self.tempVehData:
                data = self.genDataVO()
            else:
                logger.error("%s.updateView; tempVehData is %s" % (self.__class__.__name__, self.tempVehData))
        self.onViewUpdate(data)
    
    def updatePosition(self, offset):
        g_configMgr.updateSettings("offset", offset)


g_configMgr = ConfigManager(CONFIG_PATH)
g_controller = Controller(BATTLE_INJECTOR)


class MTREfficiencyUI(View):
    def _populate(self):
        logger.debug("%s._populate" % self.__class__.__name__)
        super(MTREfficiencyUI, self)._populate()
        g_controller.onViewUpdate += self.as_setDataS
        g_controller.onGUIVisibility += self.as_setVisibleS
        self.as_setSettingsS(g_configMgr.settings)
        g_controller.updateCurrentVisibility()
        g_controller.updateView()
        # g_controller.updateCurrentVisibility()

    def _dispose(self):
        super(MTREfficiencyUI, self)._dispose()
        g_controller.onViewUpdate -= self.as_setDataS

    def as_setSettingsS(self, settings):
        if self._isDAAPIInited():
            logger.debug("Calling as_setSettings with settings: {}".format(settings))
            self.flashObject.as_setSettings(settings)

    def as_setDataS(self, data):
        if self._isDAAPIInited():
            logger.debug("{}._updateData; data is {}".format(self.__class__.__name__, data))
            self.flashObject.as_setData(data)

    def as_setVisibleS(self, isVisible):
        if self._isDAAPIInited():
            self.flashObject.as_setVisible(isVisible)

    def savePositionS(self, offset):
        logger.debug("%s.savePositionS is called; offset is %s" % (self.__class__.__name__, offset))
        g_controller.updatePosition([round(pos, 2) for pos in offset]) # Округляем до двух знаков после запятой


g_entitiesFactories.addSettings(
    ViewSettings(
        BATTLE_INJECTOR, 
        View, 
        SWF_FILENAME, 
        WindowLayer.WINDOW, 
        None, 
        ScopeTemplates.DEFAULT_SCOPE
    )
)
g_entitiesFactories.addSettings(
    ViewSettings(
        BATTLE_VIEW, 
        MTREfficiencyUI, 
        None, 
        WindowLayer.UNDEFINED, 
        None, 
        ScopeTemplates.DEFAULT_SCOPE
    )
)


@override(PlayerAvatar, 'onBattleEvents')
def hooked_onBattleEvents(baseMethod, baseObject, events):
    g_controller.onBattleEvents(events)
    return baseMethod(baseObject, events)


@override(BattleSessionProvider, 'invalidateVehicleState')
def hooked_invalidateVehicleState(baseMethod, self, state, value, vehicleID=0):
    if not g_MTRData.disabled and state == VEHICLE_VIEW_STATE.DESTROYED:
        logger.debug("%s.invalidateVehicleState; vehicle destroyed; vehicleID is %s" % (self.__class__.__name__, vehicleID))
        if not g_controller.isReEntry:
            g_controller.tempVehData.data['survived_count'] -= 1
            g_controller.updateView()
    return baseMethod(self, state, value, vehicleID=0)