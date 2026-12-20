from collections.abc import Mapping
from typing import Any, TypeVar, Optional, BinaryIO, TextIO, TYPE_CHECKING

from attrs import define as _attrs_define
from attrs import field as _attrs_field

from ..types import UNSET, Unset

from ..types import UNSET, Unset
from typing import cast, Union
from typing import Union






T = TypeVar("T", bound="FilingListItem")



@_attrs_define
class FilingListItem:
    """ 
        Attributes:
            id (str):
            company_id (str):
            company_name (str):
            company_slug (str):
            title (str):
            type_code (Union[None, str]):
            type_name (Union[None, str]):
            type_description (Union[None, str]):
            released_at (str):
            fiscal_year (Union[None, int]):
            fiscal_period (Union[None, str]):
            period_end (Union[None, str]):
            status (str):
            source_name (str):
            source_licence (str):
            source_url (str):
            has_text (bool):
            char_count (Union[None, int]):
            country_code (Union[None, str]):
            file_format (Union[None, Unset, str]):
            file_extension (Union[None, Unset, str]):
            file_size (Union[None, Unset, int]):
     """

    id: str
    company_id: str
    company_name: str
    company_slug: str
    title: str
    type_code: Union[None, str]
    type_name: Union[None, str]
    type_description: Union[None, str]
    released_at: str
    fiscal_year: Union[None, int]
    fiscal_period: Union[None, str]
    period_end: Union[None, str]
    status: str
    source_name: str
    source_licence: str
    source_url: str
    has_text: bool
    char_count: Union[None, int]
    country_code: Union[None, str]
    file_format: Union[None, Unset, str] = UNSET
    file_extension: Union[None, Unset, str] = UNSET
    file_size: Union[None, Unset, int] = UNSET
    additional_properties: dict[str, Any] = _attrs_field(init=False, factory=dict)


    def to_dict(self) -> dict[str, Any]:
        id = self.id

        company_id = self.company_id

        company_name = self.company_name

        company_slug = self.company_slug

        title = self.title

        type_code: Union[None, str]
        type_code = self.type_code

        type_name: Union[None, str]
        type_name = self.type_name

        type_description: Union[None, str]
        type_description = self.type_description

        released_at = self.released_at

        fiscal_year: Union[None, int]
        fiscal_year = self.fiscal_year

        fiscal_period: Union[None, str]
        fiscal_period = self.fiscal_period

        period_end: Union[None, str]
        period_end = self.period_end

        status = self.status

        source_name = self.source_name

        source_licence = self.source_licence

        source_url = self.source_url

        has_text = self.has_text

        char_count: Union[None, int]
        char_count = self.char_count

        country_code: Union[None, str]
        country_code = self.country_code

        file_format: Union[None, Unset, str]
        if isinstance(self.file_format, Unset):
            file_format = UNSET
        else:
            file_format = self.file_format

        file_extension: Union[None, Unset, str]
        if isinstance(self.file_extension, Unset):
            file_extension = UNSET
        else:
            file_extension = self.file_extension

        file_size: Union[None, Unset, int]
        if isinstance(self.file_size, Unset):
            file_size = UNSET
        else:
            file_size = self.file_size


        field_dict: dict[str, Any] = {}
        field_dict.update(self.additional_properties)
        field_dict.update({
            "id": id,
            "company_id": company_id,
            "company_name": company_name,
            "company_slug": company_slug,
            "title": title,
            "type_code": type_code,
            "type_name": type_name,
            "type_description": type_description,
            "released_at": released_at,
            "fiscal_year": fiscal_year,
            "fiscal_period": fiscal_period,
            "period_end": period_end,
            "status": status,
            "source_name": source_name,
            "source_licence": source_licence,
            "source_url": source_url,
            "has_text": has_text,
            "char_count": char_count,
            "country_code": country_code,
        })
        if file_format is not UNSET:
            field_dict["file_format"] = file_format
        if file_extension is not UNSET:
            field_dict["file_extension"] = file_extension
        if file_size is not UNSET:
            field_dict["file_size"] = file_size

        return field_dict



    @classmethod
    def from_dict(cls: type[T], src_dict: Mapping[str, Any]) -> T:
        d = dict(src_dict)
        id = d.pop("id")

        company_id = d.pop("company_id")

        company_name = d.pop("company_name")

        company_slug = d.pop("company_slug")

        title = d.pop("title")

        def _parse_type_code(data: object) -> Union[None, str]:
            if data is None:
                return data
            return cast(Union[None, str], data)

        type_code = _parse_type_code(d.pop("type_code"))


        def _parse_type_name(data: object) -> Union[None, str]:
            if data is None:
                return data
            return cast(Union[None, str], data)

        type_name = _parse_type_name(d.pop("type_name"))


        def _parse_type_description(data: object) -> Union[None, str]:
            if data is None:
                return data
            return cast(Union[None, str], data)

        type_description = _parse_type_description(d.pop("type_description"))


        released_at = d.pop("released_at")

        def _parse_fiscal_year(data: object) -> Union[None, int]:
            if data is None:
                return data
            return cast(Union[None, int], data)

        fiscal_year = _parse_fiscal_year(d.pop("fiscal_year"))


        def _parse_fiscal_period(data: object) -> Union[None, str]:
            if data is None:
                return data
            return cast(Union[None, str], data)

        fiscal_period = _parse_fiscal_period(d.pop("fiscal_period"))


        def _parse_period_end(data: object) -> Union[None, str]:
            if data is None:
                return data
            return cast(Union[None, str], data)

        period_end = _parse_period_end(d.pop("period_end"))


        status = d.pop("status")

        source_name = d.pop("source_name")

        source_licence = d.pop("source_licence")

        source_url = d.pop("source_url")

        has_text = d.pop("has_text")

        def _parse_char_count(data: object) -> Union[None, int]:
            if data is None:
                return data
            return cast(Union[None, int], data)

        char_count = _parse_char_count(d.pop("char_count"))


        def _parse_country_code(data: object) -> Union[None, str]:
            if data is None:
                return data
            return cast(Union[None, str], data)

        country_code = _parse_country_code(d.pop("country_code"))


        def _parse_file_format(data: object) -> Union[None, Unset, str]:
            if data is None:
                return data
            if isinstance(data, Unset):
                return data
            return cast(Union[None, Unset, str], data)

        file_format = _parse_file_format(d.pop("file_format", UNSET))


        def _parse_file_extension(data: object) -> Union[None, Unset, str]:
            if data is None:
                return data
            if isinstance(data, Unset):
                return data
            return cast(Union[None, Unset, str], data)

        file_extension = _parse_file_extension(d.pop("file_extension", UNSET))


        def _parse_file_size(data: object) -> Union[None, Unset, int]:
            if data is None:
                return data
            if isinstance(data, Unset):
                return data
            return cast(Union[None, Unset, int], data)

        file_size = _parse_file_size(d.pop("file_size", UNSET))


        filing_list_item = cls(
            id=id,
            company_id=company_id,
            company_name=company_name,
            company_slug=company_slug,
            title=title,
            type_code=type_code,
            type_name=type_name,
            type_description=type_description,
            released_at=released_at,
            fiscal_year=fiscal_year,
            fiscal_period=fiscal_period,
            period_end=period_end,
            status=status,
            source_name=source_name,
            source_licence=source_licence,
            source_url=source_url,
            has_text=has_text,
            char_count=char_count,
            country_code=country_code,
            file_format=file_format,
            file_extension=file_extension,
            file_size=file_size,
        )


        filing_list_item.additional_properties = d
        return filing_list_item

    @property
    def additional_keys(self) -> list[str]:
        return list(self.additional_properties.keys())

    def __getitem__(self, key: str) -> Any:
        return self.additional_properties[key]

    def __setitem__(self, key: str, value: Any) -> None:
        self.additional_properties[key] = value

    def __delitem__(self, key: str) -> None:
        del self.additional_properties[key]

    def __contains__(self, key: str) -> bool:
        return key in self.additional_properties
