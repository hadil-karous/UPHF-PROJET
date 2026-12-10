//
// Generated file, do not edit! Created by nedtool 5.6 from /artery/src/artery/application/F2MD/BSM.msg.
//

// Disable warnings about unused variables, empty switch stmts, etc:
#ifdef _MSC_VER
#  pragma warning(disable:4101)
#  pragma warning(disable:4065)
#endif

#if defined(__clang__)
#  pragma clang diagnostic ignored "-Wshadow"
#  pragma clang diagnostic ignored "-Wconversion"
#  pragma clang diagnostic ignored "-Wunused-parameter"
#  pragma clang diagnostic ignored "-Wc++98-compat"
#  pragma clang diagnostic ignored "-Wunreachable-code-break"
#  pragma clang diagnostic ignored "-Wold-style-cast"
#elif defined(__GNUC__)
#  pragma GCC diagnostic ignored "-Wshadow"
#  pragma GCC diagnostic ignored "-Wconversion"
#  pragma GCC diagnostic ignored "-Wunused-parameter"
#  pragma GCC diagnostic ignored "-Wold-style-cast"
#  pragma GCC diagnostic ignored "-Wsuggest-attribute=noreturn"
#  pragma GCC diagnostic ignored "-Wfloat-conversion"
#endif

#include <iostream>
#include <sstream>
#include "BSM_m.h"

namespace omnetpp {

// Template pack/unpack rules. They are declared *after* a1l type-specific pack functions for multiple reasons.
// They are in the omnetpp namespace, to allow them to be found by argument-dependent lookup via the cCommBuffer argument

// Packing/unpacking an std::vector
template<typename T, typename A>
void doParsimPacking(omnetpp::cCommBuffer *buffer, const std::vector<T,A>& v)
{
    int n = v.size();
    doParsimPacking(buffer, n);
    for (int i = 0; i < n; i++)
        doParsimPacking(buffer, v[i]);
}

template<typename T, typename A>
void doParsimUnpacking(omnetpp::cCommBuffer *buffer, std::vector<T,A>& v)
{
    int n;
    doParsimUnpacking(buffer, n);
    v.resize(n);
    for (int i = 0; i < n; i++)
        doParsimUnpacking(buffer, v[i]);
}

// Packing/unpacking an std::list
template<typename T, typename A>
void doParsimPacking(omnetpp::cCommBuffer *buffer, const std::list<T,A>& l)
{
    doParsimPacking(buffer, (int)l.size());
    for (typename std::list<T,A>::const_iterator it = l.begin(); it != l.end(); ++it)
        doParsimPacking(buffer, (T&)*it);
}

template<typename T, typename A>
void doParsimUnpacking(omnetpp::cCommBuffer *buffer, std::list<T,A>& l)
{
    int n;
    doParsimUnpacking(buffer, n);
    for (int i=0; i<n; i++) {
        l.push_back(T());
        doParsimUnpacking(buffer, l.back());
    }
}

// Packing/unpacking an std::set
template<typename T, typename Tr, typename A>
void doParsimPacking(omnetpp::cCommBuffer *buffer, const std::set<T,Tr,A>& s)
{
    doParsimPacking(buffer, (int)s.size());
    for (typename std::set<T,Tr,A>::const_iterator it = s.begin(); it != s.end(); ++it)
        doParsimPacking(buffer, *it);
}

template<typename T, typename Tr, typename A>
void doParsimUnpacking(omnetpp::cCommBuffer *buffer, std::set<T,Tr,A>& s)
{
    int n;
    doParsimUnpacking(buffer, n);
    for (int i=0; i<n; i++) {
        T x;
        doParsimUnpacking(buffer, x);
        s.insert(x);
    }
}

// Packing/unpacking an std::map
template<typename K, typename V, typename Tr, typename A>
void doParsimPacking(omnetpp::cCommBuffer *buffer, const std::map<K,V,Tr,A>& m)
{
    doParsimPacking(buffer, (int)m.size());
    for (typename std::map<K,V,Tr,A>::const_iterator it = m.begin(); it != m.end(); ++it) {
        doParsimPacking(buffer, it->first);
        doParsimPacking(buffer, it->second);
    }
}

template<typename K, typename V, typename Tr, typename A>
void doParsimUnpacking(omnetpp::cCommBuffer *buffer, std::map<K,V,Tr,A>& m)
{
    int n;
    doParsimUnpacking(buffer, n);
    for (int i=0; i<n; i++) {
        K k; V v;
        doParsimUnpacking(buffer, k);
        doParsimUnpacking(buffer, v);
        m[k] = v;
    }
}

// Default pack/unpack function for arrays
template<typename T>
void doParsimArrayPacking(omnetpp::cCommBuffer *b, const T *t, int n)
{
    for (int i = 0; i < n; i++)
        doParsimPacking(b, t[i]);
}

template<typename T>
void doParsimArrayUnpacking(omnetpp::cCommBuffer *b, T *t, int n)
{
    for (int i = 0; i < n; i++)
        doParsimUnpacking(b, t[i]);
}

// Default rule to prevent compiler from choosing base class' doParsimPacking() function
template<typename T>
void doParsimPacking(omnetpp::cCommBuffer *, const T& t)
{
    throw omnetpp::cRuntimeError("Parsim error: No doParsimPacking() function for type %s", omnetpp::opp_typename(typeid(t)));
}

template<typename T>
void doParsimUnpacking(omnetpp::cCommBuffer *, T& t)
{
    throw omnetpp::cRuntimeError("Parsim error: No doParsimUnpacking() function for type %s", omnetpp::opp_typename(typeid(t)));
}

}  // namespace omnetpp

namespace veins {

// forward
template<typename T, typename A>
std::ostream& operator<<(std::ostream& out, const std::vector<T,A>& vec);

// Template rule which fires if a struct or class doesn't have operator<<
template<typename T>
inline std::ostream& operator<<(std::ostream& out,const T&) {return out;}

// operator<< for std::vector<T>
template<typename T, typename A>
inline std::ostream& operator<<(std::ostream& out, const std::vector<T,A>& vec)
{
    out.put('{');
    for(typename std::vector<T,A>::const_iterator it = vec.begin(); it != vec.end(); ++it)
    {
        if (it != vec.begin()) {
            out.put(','); out.put(' ');
        }
        out << *it;
    }
    out.put('}');
    
    char buf[32];
    sprintf(buf, " (size=%u)", (unsigned int)vec.size());
    out.write(buf, strlen(buf));
    return out;
}

Register_Class(BSM)

BSM::BSM(const char *name, short kind) : ::omnetpp::cPacket(name,kind)
{
    this->senderWidth = 0;
    this->senderLength = 0;
    this->senderMbType = 0;
    this->senderAttackType = 0;
    this->senderPseudonym = 0;
}

BSM::BSM(const BSM& other) : ::omnetpp::cPacket(other)
{
    copy(other);
}

BSM::~BSM()
{
}

BSM& BSM::operator=(const BSM& other)
{
    if (this==&other) return *this;
    ::omnetpp::cPacket::operator=(other);
    copy(other);
    return *this;
}

void BSM::copy(const BSM& other)
{
    this->senderPos = other.senderPos;
    this->senderSpeed = other.senderSpeed;
    this->senderAccel = other.senderAccel;
    this->senderHeading = other.senderHeading;
    this->senderWidth = other.senderWidth;
    this->senderLength = other.senderLength;
    this->senderAddress = other.senderAddress;
    this->senderPosConfidence = other.senderPosConfidence;
    this->senderSpeedConfidence = other.senderSpeedConfidence;
    this->senderHeadingConfidence = other.senderHeadingConfidence;
    this->senderAccelConfidence = other.senderAccelConfidence;
    this->senderMbType = other.senderMbType;
    this->senderAttackType = other.senderAttackType;
    this->senderGpsCoordinates = other.senderGpsCoordinates;
    this->senderPseudonym = other.senderPseudonym;
}

void BSM::parsimPack(omnetpp::cCommBuffer *b) const
{
    ::omnetpp::cPacket::parsimPack(b);
    doParsimPacking(b,this->senderPos);
    doParsimPacking(b,this->senderSpeed);
    doParsimPacking(b,this->senderAccel);
    doParsimPacking(b,this->senderHeading);
    doParsimPacking(b,this->senderWidth);
    doParsimPacking(b,this->senderLength);
    doParsimPacking(b,this->senderAddress);
    doParsimPacking(b,this->senderPosConfidence);
    doParsimPacking(b,this->senderSpeedConfidence);
    doParsimPacking(b,this->senderHeadingConfidence);
    doParsimPacking(b,this->senderAccelConfidence);
    doParsimPacking(b,this->senderMbType);
    doParsimPacking(b,this->senderAttackType);
    doParsimPacking(b,this->senderGpsCoordinates);
    doParsimPacking(b,this->senderPseudonym);
}

void BSM::parsimUnpack(omnetpp::cCommBuffer *b)
{
    ::omnetpp::cPacket::parsimUnpack(b);
    doParsimUnpacking(b,this->senderPos);
    doParsimUnpacking(b,this->senderSpeed);
    doParsimUnpacking(b,this->senderAccel);
    doParsimUnpacking(b,this->senderHeading);
    doParsimUnpacking(b,this->senderWidth);
    doParsimUnpacking(b,this->senderLength);
    doParsimUnpacking(b,this->senderAddress);
    doParsimUnpacking(b,this->senderPosConfidence);
    doParsimUnpacking(b,this->senderSpeedConfidence);
    doParsimUnpacking(b,this->senderHeadingConfidence);
    doParsimUnpacking(b,this->senderAccelConfidence);
    doParsimUnpacking(b,this->senderMbType);
    doParsimUnpacking(b,this->senderAttackType);
    doParsimUnpacking(b,this->senderGpsCoordinates);
    doParsimUnpacking(b,this->senderPseudonym);
}

Coord& BSM::getSenderPos()
{
    return this->senderPos;
}

void BSM::setSenderPos(const Coord& senderPos)
{
    this->senderPos = senderPos;
}

Coord& BSM::getSenderSpeed()
{
    return this->senderSpeed;
}

void BSM::setSenderSpeed(const Coord& senderSpeed)
{
    this->senderSpeed = senderSpeed;
}

Coord& BSM::getSenderAccel()
{
    return this->senderAccel;
}

void BSM::setSenderAccel(const Coord& senderAccel)
{
    this->senderAccel = senderAccel;
}

Coord& BSM::getSenderHeading()
{
    return this->senderHeading;
}

void BSM::setSenderHeading(const Coord& senderHeading)
{
    this->senderHeading = senderHeading;
}

double BSM::getSenderWidth() const
{
    return this->senderWidth;
}

void BSM::setSenderWidth(double senderWidth)
{
    this->senderWidth = senderWidth;
}

double BSM::getSenderLength() const
{
    return this->senderLength;
}

void BSM::setSenderLength(double senderLength)
{
    this->senderLength = senderLength;
}

inet::MACAddress& BSM::getSenderAddress()
{
    return this->senderAddress;
}

void BSM::setSenderAddress(const inet::MACAddress& senderAddress)
{
    this->senderAddress = senderAddress;
}

Coord& BSM::getSenderPosConfidence()
{
    return this->senderPosConfidence;
}

void BSM::setSenderPosConfidence(const Coord& senderPosConfidence)
{
    this->senderPosConfidence = senderPosConfidence;
}

Coord& BSM::getSenderSpeedConfidence()
{
    return this->senderSpeedConfidence;
}

void BSM::setSenderSpeedConfidence(const Coord& senderSpeedConfidence)
{
    this->senderSpeedConfidence = senderSpeedConfidence;
}

Coord& BSM::getSenderHeadingConfidence()
{
    return this->senderHeadingConfidence;
}

void BSM::setSenderHeadingConfidence(const Coord& senderHeadingConfidence)
{
    this->senderHeadingConfidence = senderHeadingConfidence;
}

Coord& BSM::getSenderAccelConfidence()
{
    return this->senderAccelConfidence;
}

void BSM::setSenderAccelConfidence(const Coord& senderAccelConfidence)
{
    this->senderAccelConfidence = senderAccelConfidence;
}

int BSM::getSenderMbType() const
{
    return this->senderMbType;
}

void BSM::setSenderMbType(int senderMbType)
{
    this->senderMbType = senderMbType;
}

int BSM::getSenderAttackType() const
{
    return this->senderAttackType;
}

void BSM::setSenderAttackType(int senderAttackType)
{
    this->senderAttackType = senderAttackType;
}

Coord& BSM::getSenderGpsCoordinates()
{
    return this->senderGpsCoordinates;
}

void BSM::setSenderGpsCoordinates(const Coord& senderGpsCoordinates)
{
    this->senderGpsCoordinates = senderGpsCoordinates;
}

unsigned long BSM::getSenderPseudonym() const
{
    return this->senderPseudonym;
}

void BSM::setSenderPseudonym(unsigned long senderPseudonym)
{
    this->senderPseudonym = senderPseudonym;
}

class BSMDescriptor : public omnetpp::cClassDescriptor
{
  private:
    mutable const char **propertynames;
  public:
    BSMDescriptor();
    virtual ~BSMDescriptor();

    virtual bool doesSupport(omnetpp::cObject *obj) const override;
    virtual const char **getPropertyNames() const override;
    virtual const char *getProperty(const char *propertyname) const override;
    virtual int getFieldCount() const override;
    virtual const char *getFieldName(int field) const override;
    virtual int findField(const char *fieldName) const override;
    virtual unsigned int getFieldTypeFlags(int field) const override;
    virtual const char *getFieldTypeString(int field) const override;
    virtual const char **getFieldPropertyNames(int field) const override;
    virtual const char *getFieldProperty(int field, const char *propertyname) const override;
    virtual int getFieldArraySize(void *object, int field) const override;

    virtual const char *getFieldDynamicTypeString(void *object, int field, int i) const override;
    virtual std::string getFieldValueAsString(void *object, int field, int i) const override;
    virtual bool setFieldValueAsString(void *object, int field, int i, const char *value) const override;

    virtual const char *getFieldStructName(int field) const override;
    virtual void *getFieldStructValuePointer(void *object, int field, int i) const override;
};

Register_ClassDescriptor(BSMDescriptor)

BSMDescriptor::BSMDescriptor() : omnetpp::cClassDescriptor("veins::BSM", "omnetpp::cPacket")
{
    propertynames = nullptr;
}

BSMDescriptor::~BSMDescriptor()
{
    delete[] propertynames;
}

bool BSMDescriptor::doesSupport(omnetpp::cObject *obj) const
{
    return dynamic_cast<BSM *>(obj)!=nullptr;
}

const char **BSMDescriptor::getPropertyNames() const
{
    if (!propertynames) {
        static const char *names[] = {  nullptr };
        omnetpp::cClassDescriptor *basedesc = getBaseClassDescriptor();
        const char **basenames = basedesc ? basedesc->getPropertyNames() : nullptr;
        propertynames = mergeLists(basenames, names);
    }
    return propertynames;
}

const char *BSMDescriptor::getProperty(const char *propertyname) const
{
    omnetpp::cClassDescriptor *basedesc = getBaseClassDescriptor();
    return basedesc ? basedesc->getProperty(propertyname) : nullptr;
}

int BSMDescriptor::getFieldCount() const
{
    omnetpp::cClassDescriptor *basedesc = getBaseClassDescriptor();
    return basedesc ? 15+basedesc->getFieldCount() : 15;
}

unsigned int BSMDescriptor::getFieldTypeFlags(int field) const
{
    omnetpp::cClassDescriptor *basedesc = getBaseClassDescriptor();
    if (basedesc) {
        if (field < basedesc->getFieldCount())
            return basedesc->getFieldTypeFlags(field);
        field -= basedesc->getFieldCount();
    }
    static unsigned int fieldTypeFlags[] = {
        FD_ISCOMPOUND,
        FD_ISCOMPOUND,
        FD_ISCOMPOUND,
        FD_ISCOMPOUND,
        FD_ISEDITABLE,
        FD_ISEDITABLE,
        FD_ISCOMPOUND,
        FD_ISCOMPOUND,
        FD_ISCOMPOUND,
        FD_ISCOMPOUND,
        FD_ISCOMPOUND,
        FD_ISEDITABLE,
        FD_ISEDITABLE,
        FD_ISCOMPOUND,
        FD_ISEDITABLE,
    };
    return (field>=0 && field<15) ? fieldTypeFlags[field] : 0;
}

const char *BSMDescriptor::getFieldName(int field) const
{
    omnetpp::cClassDescriptor *basedesc = getBaseClassDescriptor();
    if (basedesc) {
        if (field < basedesc->getFieldCount())
            return basedesc->getFieldName(field);
        field -= basedesc->getFieldCount();
    }
    static const char *fieldNames[] = {
        "senderPos",
        "senderSpeed",
        "senderAccel",
        "senderHeading",
        "senderWidth",
        "senderLength",
        "senderAddress",
        "senderPosConfidence",
        "senderSpeedConfidence",
        "senderHeadingConfidence",
        "senderAccelConfidence",
        "senderMbType",
        "senderAttackType",
        "senderGpsCoordinates",
        "senderPseudonym",
    };
    return (field>=0 && field<15) ? fieldNames[field] : nullptr;
}

int BSMDescriptor::findField(const char *fieldName) const
{
    omnetpp::cClassDescriptor *basedesc = getBaseClassDescriptor();
    int base = basedesc ? basedesc->getFieldCount() : 0;
    if (fieldName[0]=='s' && strcmp(fieldName, "senderPos")==0) return base+0;
    if (fieldName[0]=='s' && strcmp(fieldName, "senderSpeed")==0) return base+1;
    if (fieldName[0]=='s' && strcmp(fieldName, "senderAccel")==0) return base+2;
    if (fieldName[0]=='s' && strcmp(fieldName, "senderHeading")==0) return base+3;
    if (fieldName[0]=='s' && strcmp(fieldName, "senderWidth")==0) return base+4;
    if (fieldName[0]=='s' && strcmp(fieldName, "senderLength")==0) return base+5;
    if (fieldName[0]=='s' && strcmp(fieldName, "senderAddress")==0) return base+6;
    if (fieldName[0]=='s' && strcmp(fieldName, "senderPosConfidence")==0) return base+7;
    if (fieldName[0]=='s' && strcmp(fieldName, "senderSpeedConfidence")==0) return base+8;
    if (fieldName[0]=='s' && strcmp(fieldName, "senderHeadingConfidence")==0) return base+9;
    if (fieldName[0]=='s' && strcmp(fieldName, "senderAccelConfidence")==0) return base+10;
    if (fieldName[0]=='s' && strcmp(fieldName, "senderMbType")==0) return base+11;
    if (fieldName[0]=='s' && strcmp(fieldName, "senderAttackType")==0) return base+12;
    if (fieldName[0]=='s' && strcmp(fieldName, "senderGpsCoordinates")==0) return base+13;
    if (fieldName[0]=='s' && strcmp(fieldName, "senderPseudonym")==0) return base+14;
    return basedesc ? basedesc->findField(fieldName) : -1;
}

const char *BSMDescriptor::getFieldTypeString(int field) const
{
    omnetpp::cClassDescriptor *basedesc = getBaseClassDescriptor();
    if (basedesc) {
        if (field < basedesc->getFieldCount())
            return basedesc->getFieldTypeString(field);
        field -= basedesc->getFieldCount();
    }
    static const char *fieldTypeStrings[] = {
        "Coord",
        "Coord",
        "Coord",
        "Coord",
        "double",
        "double",
        "inet::MACAddress",
        "Coord",
        "Coord",
        "Coord",
        "Coord",
        "int",
        "int",
        "Coord",
        "unsigned long",
    };
    return (field>=0 && field<15) ? fieldTypeStrings[field] : nullptr;
}

const char **BSMDescriptor::getFieldPropertyNames(int field) const
{
    omnetpp::cClassDescriptor *basedesc = getBaseClassDescriptor();
    if (basedesc) {
        if (field < basedesc->getFieldCount())
            return basedesc->getFieldPropertyNames(field);
        field -= basedesc->getFieldCount();
    }
    switch (field) {
        default: return nullptr;
    }
}

const char *BSMDescriptor::getFieldProperty(int field, const char *propertyname) const
{
    omnetpp::cClassDescriptor *basedesc = getBaseClassDescriptor();
    if (basedesc) {
        if (field < basedesc->getFieldCount())
            return basedesc->getFieldProperty(field, propertyname);
        field -= basedesc->getFieldCount();
    }
    switch (field) {
        default: return nullptr;
    }
}

int BSMDescriptor::getFieldArraySize(void *object, int field) const
{
    omnetpp::cClassDescriptor *basedesc = getBaseClassDescriptor();
    if (basedesc) {
        if (field < basedesc->getFieldCount())
            return basedesc->getFieldArraySize(object, field);
        field -= basedesc->getFieldCount();
    }
    BSM *pp = (BSM *)object; (void)pp;
    switch (field) {
        default: return 0;
    }
}

const char *BSMDescriptor::getFieldDynamicTypeString(void *object, int field, int i) const
{
    omnetpp::cClassDescriptor *basedesc = getBaseClassDescriptor();
    if (basedesc) {
        if (field < basedesc->getFieldCount())
            return basedesc->getFieldDynamicTypeString(object,field,i);
        field -= basedesc->getFieldCount();
    }
    BSM *pp = (BSM *)object; (void)pp;
    switch (field) {
        default: return nullptr;
    }
}

std::string BSMDescriptor::getFieldValueAsString(void *object, int field, int i) const
{
    omnetpp::cClassDescriptor *basedesc = getBaseClassDescriptor();
    if (basedesc) {
        if (field < basedesc->getFieldCount())
            return basedesc->getFieldValueAsString(object,field,i);
        field -= basedesc->getFieldCount();
    }
    BSM *pp = (BSM *)object; (void)pp;
    switch (field) {
        case 0: {std::stringstream out; out << pp->getSenderPos(); return out.str();}
        case 1: {std::stringstream out; out << pp->getSenderSpeed(); return out.str();}
        case 2: {std::stringstream out; out << pp->getSenderAccel(); return out.str();}
        case 3: {std::stringstream out; out << pp->getSenderHeading(); return out.str();}
        case 4: return double2string(pp->getSenderWidth());
        case 5: return double2string(pp->getSenderLength());
        case 6: {std::stringstream out; out << pp->getSenderAddress(); return out.str();}
        case 7: {std::stringstream out; out << pp->getSenderPosConfidence(); return out.str();}
        case 8: {std::stringstream out; out << pp->getSenderSpeedConfidence(); return out.str();}
        case 9: {std::stringstream out; out << pp->getSenderHeadingConfidence(); return out.str();}
        case 10: {std::stringstream out; out << pp->getSenderAccelConfidence(); return out.str();}
        case 11: return long2string(pp->getSenderMbType());
        case 12: return long2string(pp->getSenderAttackType());
        case 13: {std::stringstream out; out << pp->getSenderGpsCoordinates(); return out.str();}
        case 14: return ulong2string(pp->getSenderPseudonym());
        default: return "";
    }
}

bool BSMDescriptor::setFieldValueAsString(void *object, int field, int i, const char *value) const
{
    omnetpp::cClassDescriptor *basedesc = getBaseClassDescriptor();
    if (basedesc) {
        if (field < basedesc->getFieldCount())
            return basedesc->setFieldValueAsString(object,field,i,value);
        field -= basedesc->getFieldCount();
    }
    BSM *pp = (BSM *)object; (void)pp;
    switch (field) {
        case 4: pp->setSenderWidth(string2double(value)); return true;
        case 5: pp->setSenderLength(string2double(value)); return true;
        case 11: pp->setSenderMbType(string2long(value)); return true;
        case 12: pp->setSenderAttackType(string2long(value)); return true;
        case 14: pp->setSenderPseudonym(string2ulong(value)); return true;
        default: return false;
    }
}

const char *BSMDescriptor::getFieldStructName(int field) const
{
    omnetpp::cClassDescriptor *basedesc = getBaseClassDescriptor();
    if (basedesc) {
        if (field < basedesc->getFieldCount())
            return basedesc->getFieldStructName(field);
        field -= basedesc->getFieldCount();
    }
    switch (field) {
        case 0: return omnetpp::opp_typename(typeid(Coord));
        case 1: return omnetpp::opp_typename(typeid(Coord));
        case 2: return omnetpp::opp_typename(typeid(Coord));
        case 3: return omnetpp::opp_typename(typeid(Coord));
        case 6: return omnetpp::opp_typename(typeid(inet::MACAddress));
        case 7: return omnetpp::opp_typename(typeid(Coord));
        case 8: return omnetpp::opp_typename(typeid(Coord));
        case 9: return omnetpp::opp_typename(typeid(Coord));
        case 10: return omnetpp::opp_typename(typeid(Coord));
        case 13: return omnetpp::opp_typename(typeid(Coord));
        default: return nullptr;
    };
}

void *BSMDescriptor::getFieldStructValuePointer(void *object, int field, int i) const
{
    omnetpp::cClassDescriptor *basedesc = getBaseClassDescriptor();
    if (basedesc) {
        if (field < basedesc->getFieldCount())
            return basedesc->getFieldStructValuePointer(object, field, i);
        field -= basedesc->getFieldCount();
    }
    BSM *pp = (BSM *)object; (void)pp;
    switch (field) {
        case 0: return (void *)(&pp->getSenderPos()); break;
        case 1: return (void *)(&pp->getSenderSpeed()); break;
        case 2: return (void *)(&pp->getSenderAccel()); break;
        case 3: return (void *)(&pp->getSenderHeading()); break;
        case 6: return (void *)(&pp->getSenderAddress()); break;
        case 7: return (void *)(&pp->getSenderPosConfidence()); break;
        case 8: return (void *)(&pp->getSenderSpeedConfidence()); break;
        case 9: return (void *)(&pp->getSenderHeadingConfidence()); break;
        case 10: return (void *)(&pp->getSenderAccelConfidence()); break;
        case 13: return (void *)(&pp->getSenderGpsCoordinates()); break;
        default: return nullptr;
    }
}

} // namespace veins

