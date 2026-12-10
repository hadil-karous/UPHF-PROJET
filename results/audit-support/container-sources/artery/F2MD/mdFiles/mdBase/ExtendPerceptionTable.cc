/*******************************************************************************
 * @author  Jiahao Zhang (original), adapted for r1 CPM ASN.1 by Sarra (2024)
 *
 * TAM (Trusted Autonomous Mobility)
 * Copyright (c) 2013, 2023 Institut de Recherche Technologique SystemX
 * All rights reserved.
 *******************************************************************************/

#include "ExtendPerceptionTable.h"

/**
 * @brief update the extended perception table
 * when receiving or transmitting a cpm
 * Adapted from r2 CPM (payload.cpmContainers) to r1 CPM (cpm.cpmParameters)
 */
void ExtendPerceptionTable::updateTable(const vanetza::asn1::Cpm* cpm, int64_t currentTime){

    // r1: header uses stationID (not stationId)
    auto observerID = (*cpm)->header.stationID;

    // r1: no referenceTime in managementContainer — use currentTime
    long LastUpdateTime = currentTime;

    // r1: referencePosition is in managementContainer
    auto refPosition = (*cpm)->cpm.cpmParameters.managementContainer.referencePosition;

    // r1: perceivedObjectContainer is a direct pointer (not a wrapped container list)
    const PerceivedObjectContainer_t* poc = (*cpm)->cpm.cpmParameters.perceivedObjectContainer;
    if (poc == nullptr) return;

    int perceivedObjSize = poc->list.count;
    for (int j = 0; j < perceivedObjSize; j++) {
        auto perceivedObject = poc->list.array[j];
        if (perceivedObject == nullptr) continue;

        auto res = this->find(perceivedObject->objectID);

        ExtendPerceivedObject newEPO;
        PerceivedObject_t* newperceivedObject =
            (PerceivedObject_t*)vanetza::asn1::copy(asn_DEF_PerceivedObject, perceivedObject);
        newEPO.LastUpdateTime = LastUpdateTime;
        newEPO.ObjectInfo = *newperceivedObject;
        newEPO.LastRecordTime = currentTime;
        newEPO.ObserverID = observerID;
        newEPO.PerceivedObjectID = perceivedObject->objectID;
        newEPO.ReferencePosition = refPosition;

        if (res.second == false) {
            this->ExtendPerceptionList.insert(newEPO);
        } else {
            this->ExtendPerceptionList.erase(res.first);
            this->ExtendPerceptionList.insert(newEPO);
        }
    }

    // delete all old objects
    this->updateTable(currentTime);
}

/**
 * @brief delete all old perceived objects (no updating over 5s)
 */
void ExtendPerceptionTable::updateTable(int64_t currentTime){
    for (auto it = this->ExtendPerceptionList.begin();
         it != this->ExtendPerceptionList.end();) {
        if ((currentTime - (*it).LastRecordTime) > MAX_MEMORY_EPO) {
            it = this->ExtendPerceptionList.erase(it);
        } else {
            ++it;
        }
    }
    this->LastTimeStamp = currentTime;
}

std::pair<ExtendPerceivedObject, bool> ExtendPerceptionTable::getObjInfo(int objID){
    auto res = this->find(objID);
    if (res.second == false) {
        ExtendPerceivedObject* p = nullptr;
        return std::make_pair(*p, false);
    } else {
        auto EPO = *res.first;
        return std::make_pair(EPO, true);
    }
}

std::pair<std::set<ExtendPerceivedObject>::iterator, bool>
ExtendPerceptionTable::find(int objID){
    std::set<ExtendPerceivedObject>::iterator it;
    it = std::find(this->ExtendPerceptionList.begin(),
                   this->ExtendPerceptionList.end(), objID);
    if (it == this->ExtendPerceptionList.end()) {
        return std::make_pair(it, false);
    } else {
        return std::make_pair(it, true);
    }
}
